"""
M3: Vector Episodic Memory (nomic-embed-text + FAISS / Cosine Top-3 Retrieval).

Encodes each completed episode into a dense embedding via Ollama's `nomic-embed-text`
model, indexes it in FAISS (with automatic NumPy cosine-similarity fallback), and
retrieves the top-3 most semantically similar past episodes for each new alert.
"""

from difflib import SequenceMatcher
import http.client
import json
from pathlib import Path
from urllib.parse import urlparse
import numpy as np
from base_memory import BaseMemoryModule

try:
    import faiss  # type: ignore
    HAS_FAISS = True
except ImportError:
    HAS_FAISS = False


class VectorEpisodicMemory(BaseMemoryModule):
    """Stores episode embeddings and retrieves top-k similar past cases."""

    mode_name = "M3_vector_store"

    def __init__(
        self,
        embed_model: str = "nomic-embed-text",
        embed_url: str = "http://localhost:11434/api/embed",
        top_k: int = 3,
    ):
        self.embed_model = embed_model
        self.top_k = top_k
        self.records: list[dict] = []
        self.vectors: np.ndarray | None = None  # Shape: (N, D), L2-normalized float32

        parsed = urlparse(embed_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 11434
        self.path = parsed.path or "/api/embed"

    def _embed_text(self, text: str) -> np.ndarray:
        """Compute an L2-normalized float32 embedding vector using Ollama nomic-embed-text."""
        payload = json.dumps({
            "model": self.embed_model,
            "input": text,
            "keep_alive": "15m",
        })
        conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        try:
            conn.request("POST", self.path, body=payload, headers={"Content-Type": "application/json"})
            raw = conn.getresponse().read().decode("utf-8")
            data = json.loads(raw)
            emb_list = data.get("embeddings") or []
            if not emb_list and "embedding" in data:
                emb_list = [data["embedding"]]
            vec = np.array(emb_list[0], dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            return vec / norm if norm > 1e-12 else vec
        finally:
            conn.close()

    @staticmethod
    def _build_query_text(episode_obs: dict) -> str:
        return (
            f"Device: {episode_obs.get('device', '')} | "
            f"Category: {episode_obs.get('category', '')} | "
            f"Alert: {episode_obs.get('alert', '')} | "
            f"Notes: {episode_obs.get('operator_notes', '')}"
        )

    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        if not self.records or self.vectors is None or len(self.records) == 0:
            return "", []

        query_vec = self._embed_text(self._build_query_text(episode_obs))
        k = min(self.top_k, len(self.records))

        if HAS_FAISS:
            dim = self.vectors.shape[1]
            index = faiss.IndexFlatIP(dim)  # Inner product on L2-normalized vectors == cosine similarity
            index.add(self.vectors)
            scores, indices = index.search(query_vec.reshape(1, -1), k)
            top_indices = indices[0].tolist()
            top_scores = scores[0].tolist()
        else:
            sims = self.vectors @ query_vec
            top_indices = np.argsort(sims)[::-1][:k].tolist()
            top_scores = [float(sims[i]) for i in top_indices]

        retrieved_ids: list[str] = []
        lines = [
            f"[PAST TROUBLESHOOTING MEMORY - TOP {k} SIMILAR VECTOR CASES]",
            "Use these semantically matched past cases as reference; always verify the active device with tools:",
        ]

        for rank, (idx, sim_score) in enumerate(zip(top_indices, top_scores), start=1):
            rec = self.records[idx]
            retrieved_ids.append(rec["episode_id"])
            lines.append(
                f"{rank}. (sim={sim_score:.2f}) Episode {rec['episode_id']} | "
                f"Device: {rec['device']} ({rec['category']}) | Alert: {rec['alert']} | "
                f"Submitted Root Cause: {rec['submitted_root_cause']} | "
                f"Submitted Action: {rec['submitted_action']} | Outcome: {rec['outcome']}"
            )

        return "\n".join(lines), retrieved_ids

    def update(self, episode: dict, steps: list[dict], score: dict) -> dict:
        submitted = score.get("submitted") or {}
        outcome = "SOLVED" if score.get("episode_solved") else "FAILED"
        ep_id = episode.get("episode_id", "")

        # Embed using symptom/alert signature so retrieval matches future incoming alerts cleanly
        index_text = self._build_query_text(episode)
        vec = self._embed_text(index_text).reshape(1, -1)

        entry = {
            "episode_id": ep_id,
            "device": episode.get("device", ""),
            "category": episode.get("category", ""),
            "alert": episode.get("alert", ""),
            "operator_notes": episode.get("operator_notes", ""),
            "submitted_root_cause": submitted.get("root_cause", "none"),
            "submitted_action": submitted.get("action", "none"),
            "outcome": outcome,
        }

        self.records.append(entry)
        self.vectors = vec if self.vectors is None else np.vstack([self.vectors, vec])

        return {
            "stored": True,
            "backend": "faiss" if HAS_FAISS else "numpy_cosine",
            "total_indexed": len(self.records),
        }

    def save(self, filepath: Path | str) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        vec_path = path.with_suffix(".npy")

        if self.vectors is not None:
            np.save(vec_path, self.vectors)

        payload = {
            "mode": self.mode_name,
            "embed_model": self.embed_model,
            "backend": "faiss" if HAS_FAISS else "numpy_cosine",
            "top_k": self.top_k,
            "count": len(self.records),
            "vectors_file": vec_path.name,
            "records": self.records,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self, filepath: Path | str) -> None:
        path = Path(filepath)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        self.records = list(data.get("records", []))
        vec_path = path.with_suffix(".npy")
        if vec_path.exists() and self.records:
            self.vectors = np.load(vec_path).astype(np.float32)