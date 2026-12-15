"""
M2: Running Summary Memory (~300 Words).

After every episode, uses the local Ollama LLM to compress the previous running
summary together with the newly completed episode into a single ~300-word
troubleshooting field summary.
"""

import http.client
import json
from pathlib import Path
from urllib.parse import urlparse
from base_memory import BaseMemoryModule


class RunningSummaryMemory(BaseMemoryModule):
    """Maintains an evolving ~300-word natural language summary of all past episodes."""

    mode_name = "M2_running_summary"

    def __init__(
        self,
        model_name: str = "qwen3:8b",
        endpoint_url: str = "http://localhost:11434/api/chat",
        target_words: int = 300,
    ):
        self.model_name = model_name
        self.target_words = target_words
        self.summary_text: str = ""
        self.episodes_seen: int = 0
        self.history_ids: list[str] = []

        parsed = urlparse(endpoint_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 11434
        self.path = parsed.path or "/api/chat"

    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        if not self.summary_text.strip():
            return "", []

        block = (
            f"[PAST TROUBLESHOOTING MEMORY - RUNNING SUMMARY ({self.episodes_seen} EPISODES)]\n"
            "Use this accumulated field summary as reference; always verify the active device with tools:\n"
            f"{self.summary_text.strip()}"
        )
        return block, [f"running_summary_ep{self.episodes_seen}"]

    def _call_summarizer(self, episode_digest: str) -> str:
        prompt = (
            f"Update the cumulative IIoT troubleshooting memory summary below by integrating "
            f"the newest completed episode. Keep the entire updated summary concise and close to "
            f"{self.target_words} words (maximum 330 words). Preserve exact alarm codes, snake_case "
            f"root_cause tokens, diagnostic probes, and canonical corrective actions learned so far.\n\n"
            f"PREVIOUS SUMMARY:\n{self.summary_text or '(None yet - this is the first episode)'}\n\n"
            f"NEWEST EPISODE:\n{episode_digest}\n\n"
            f"Write ONLY the updated ~{self.target_words}-word summary paragraph(s) without headings or filler. /no_think"
        )

        payload = json.dumps({
            "model": self.model_name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "keep_alive": "15m",
            "options": {"temperature": 0.0, "num_ctx": 2048, "num_predict": 450},
        })

        conn = http.client.HTTPConnection(self.host, self.port, timeout=120)
        try:
            conn.request("POST", self.path, body=payload, headers={"Content-Type": "application/json"})
            raw = conn.getresponse().read().decode("utf-8")
            data = json.loads(raw)
            updated = (data.get("message", {}).get("content") or "").strip()
            return updated if updated else self.summary_text
        finally:
            conn.close()

    def update(self, episode: dict, steps: list[dict], score: dict) -> dict:
        submitted = score.get("submitted") or {}
        outcome = "SOLVED" if score.get("episode_solved") else "FAILED"
        ep_id = episode.get("episode_id", "")

        digest = (
            f"Episode {ep_id} | Device: {episode.get('device')} ({episode.get('category')}) | "
            f"Alert: {episode.get('alert')} | Submitted root_cause: {submitted.get('root_cause', 'none')} | "
            f"Submitted action: {submitted.get('action', 'none')} | Outcome: {outcome}"
        )

        self.summary_text = self._call_summarizer(digest)
        self.episodes_seen += 1
        self.history_ids.append(ep_id)

        word_count = len(self.summary_text.split())
        return {
            "stored": True,
            "episodes_seen": self.episodes_seen,
            "summary_word_count": word_count,
        }

    def save(self, filepath: Path | str) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": self.mode_name,
            "model": self.model_name,
            "target_words": self.target_words,
            "episodes_seen": self.episodes_seen,
            "word_count": len(self.summary_text.split()),
            "history_ids": self.history_ids,
            "summary_text": self.summary_text,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self, filepath: Path | str) -> None:
        path = Path(filepath)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        self.episodes_seen = int(data.get("episodes_seen", 0))
        self.history_ids = list(data.get("history_ids", []))
        self.summary_text = str(data.get("summary_text", ""))