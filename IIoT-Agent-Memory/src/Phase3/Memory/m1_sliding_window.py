"""
M1: Sliding Window Memory (Last 3 Episodes).

Maintains a fixed-size FIFO queue (window_size=3) of the most recent completed
troubleshooting episodes. Before a new episode starts, the last 3 episode records
are formatted into the agent's prompt context.
"""

from collections import deque
import json
from pathlib import Path
from base_memory import BaseMemoryModule


class SlidingWindowMemory(BaseMemoryModule):
    """Stores and retrieves a rolling window of the last N completed episodes."""

    mode_name = "M1_sliding_window"

    def __init__(self, window_size: int = 3):
        self.window_size = window_size
        self.window: deque[dict] = deque(maxlen=window_size)

    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        if not self.window:
            return "", []

        retrieved_ids = [item["episode_id"] for item in self.window]
        lines = [
            f"[PAST TROUBLESHOOTING MEMORY - LAST {len(self.window)} EPISODE(S)]",
            "Use these recent cases as reference only; always verify the active device with tools:",
        ]
        for idx, item in enumerate(self.window, start=1):
            lines.append(
                f"{idx}. Episode {item['episode_id']} | Device: {item['device']} ({item['category']}) | "
                f"Alert: {item['alert']} | Submitted Root Cause: {item['submitted_root_cause']} | "
                f"Submitted Action: {item['submitted_action']} | Outcome: {item['outcome']}"
            )

        return "\n".join(lines), retrieved_ids

    def update(self, episode: dict, steps: list[dict], score: dict) -> dict:
        submitted = score.get("submitted") or {}
        entry = {
            "episode_id": episode.get("episode_id", ""),
            "device": episode.get("device", ""),
            "category": episode.get("category", ""),
            "alert": episode.get("alert", ""),
            "submitted_root_cause": submitted.get("root_cause", "none"),
            "submitted_action": submitted.get("action", "none"),
            "outcome": "SOLVED" if score.get("episode_solved") else "FAILED",
        }
        self.window.append(entry)
        return {
            "stored": True,
            "window_count": len(self.window),
            "window_ids": [item["episode_id"] for item in self.window],
        }

    def save(self, filepath: Path | str) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": self.mode_name,
            "window_size": self.window_size,
            "count": len(self.window),
            "episodes": list(self.window),
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self, filepath: Path | str) -> None:
        path = Path(filepath)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        self.window = deque(data.get("episodes", []), maxlen=self.window_size)