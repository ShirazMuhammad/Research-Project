"""
M4: Experiential Lessons Memory (Semantic Distillation, Deduplication & Top-3 Retrieval).

After each episode, prompts the LLM to distill 1 to 3 generalizable plain-text
troubleshooting rules ("lessons learned"). Duplicate or near-duplicate rules are
filtered out, and the top-3 most relevant rules are retrieved for each new alert.
"""

from difflib import SequenceMatcher
import http.client
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from base_memory import BaseMemoryModule


class ExperientialLessonsMemory(BaseMemoryModule):
    """Distills, deduplicates, stores, and retrieves reusable diagnostic rules."""

    mode_name = "M4_experiential_lessons"

    def __init__(
        self,
        model_name: str = "qwen3:8b",
        endpoint_url: str = "http://localhost:11434/api/chat",
        top_k: int = 3,
        dedup_threshold: float = 0.82,
    ):
        self.model_name = model_name
        self.top_k = top_k
        self.dedup_threshold = dedup_threshold
        self.lessons: list[dict] = []  # Each: {"lesson_id": "L001", "source_ep": ..., "category": ..., "text": ...}

        parsed = urlparse(endpoint_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 11434
        self.path = parsed.path or "/api/chat"

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return {t for t in re.findall(r"[a-z0-9_-]+", text.lower()) if len(t) > 2}

    def _is_duplicate(self, candidate_text: str) -> bool:
        cand_norm = " ".join(candidate_text.lower().split())
        for existing in self.lessons:
            ex_norm = " ".join(existing["text"].lower().split())
            if cand_norm == ex_norm:
                return True
            if SequenceMatcher(None, cand_norm, ex_norm).ratio() >= self.dedup_threshold:
                return True
        return False

    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        if not self.lessons:
            return "", []

        query_str = (
            f"{episode_obs.get('device', '')} {episode_obs.get('category', '')} "
            f"{episode_obs.get('alert', '')} {episode_obs.get('operator_notes', '')}"
        )
        q_tokens = self._tokenize(query_str)
        target_cat = str(episode_obs.get("category", "")).lower()

        scored: list[tuple[float, dict]] = []
        for lesson in self.lessons:
            l_tokens = self._tokenize(lesson["text"])
            overlap = len(q_tokens & l_tokens)
            cat_bonus = 2.0 if lesson.get("category", "").lower() == target_cat else 0.0
            scored.append((overlap + cat_bonus, lesson))

        # Sort by relevance score descending, breaking ties by most recent lesson
        scored.sort(key=lambda x: (x[0], x[1]["lesson_id"]), reverse=True)
        top_items = [item for _, item in scored[: self.top_k]]

        retrieved_ids = [item["lesson_id"] for item in top_items]
        lines = [
            f"[PAST TROUBLESHOOTING MEMORY - TOP {len(top_items)} EXPERIENTIAL LESSONS]",
            "Apply these distilled diagnostic rules when relevant, and verify with tools:",
        ]
        for idx, item in enumerate(top_items, start=1):
            lines.append(f"{idx}. [{item['lesson_id']}] {item['text']}")

        return "\n".join(lines), retrieved_ids

    def _distill_lessons(self, episode_summary: str) -> list[str]:
        prompt = (
            "You are an IIoT troubleshooting coach. Based on the completed episode below, "
            "write 1 to 3 concise, generalizable diagnostic rules (one sentence each) that "
            "will help solve similar faults accurately in the future. Include exact alarm codes, "
            "diagnostic probe names, snake_case root_cause tokens, and canonical action tokens.\n\n"
            f"{episode_summary}\n\n"
            "Return ONLY a JSON list of 1 to 3 strings, e.g. [\"Rule 1...\", \"Rule 2...\"]. /no_think"
        )

        payload = json.dumps({
            "model": self.model_name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "keep_alive": "15m",
            "options": {"temperature": 0.0, "num_ctx": 2048, "num_predict": 260},
        })

        conn = http.client.HTTPConnection(self.host, self.port, timeout=120)
        try:
            conn.request("POST", self.path, body=payload, headers={"Content-Type": "application/json"})
            raw = conn.getresponse().read().decode("utf-8")
            content = (json.loads(raw).get("message", {}).get("content") or "").strip()
        finally:
            conn.close()

        # Parse JSON array of lesson strings cleanly
        match = re.search(r"\[.*\]", content, re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()][:3]
            except json.JSONDecodeError:
                pass

        # Fallback: split non-empty lines if model returned bullet points
        lines = [re.sub(r"^[-*\d.)\s]+", "", ln).strip() for ln in content.splitlines() if ln.strip()]
        return [ln for ln in lines if len(ln) > 15][:3]

    def update(self, episode: dict, steps: list[dict], score: dict) -> dict:
        submitted = score.get("submitted") or {}
        outcome = "SOLVED" if score.get("episode_solved") else "FAILED"
        ep_id = episode.get("episode_id", "")

        # Extract tools called and any error observations so failed episodes teach recovery rules too
        tools_used = [s.get("tool") for s in steps if s.get("tool")]
        summary = (
            f"Episode: {ep_id} | Device: {episode.get('device')} ({episode.get('category')}) | "
            f"Alert: {episode.get('alert')} | Notes: {episode.get('operator_notes')} | "
            f"Tools Called: {tools_used} | Submitted: {submitted} | Outcome: {outcome}"
        )

        raw_lessons = self._distill_lessons(summary)
        added_ids: list[str] = []
        skipped_dups = 0

        for text in raw_lessons:
            if self._is_duplicate(text):
                skipped_dups += 1
                continue
            lesson_id = f"L{len(self.lessons) + 1:03d}"
            self.lessons.append({
                "lesson_id": lesson_id,
                "source_ep": ep_id,
                "category": episode.get("category", ""),
                "outcome": outcome,
                "text": text,
            })
            added_ids.append(lesson_id)

        return {
            "stored": len(added_ids) > 0,
            "added_lesson_ids": added_ids,
            "duplicates_skipped": skipped_dups,
            "total_lessons": len(self.lessons),
        }

    def save(self, filepath: Path | str) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": self.mode_name,
            "model": self.model_name,
            "top_k": self.top_k,
            "total_lessons": len(self.lessons),
            "lessons": self.lessons,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self, filepath: Path | str) -> None:
        path = Path(filepath)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        self.lessons = list(data.get("lessons", []))