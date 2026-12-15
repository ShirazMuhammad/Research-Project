"""
M0: Stateless Control Baseline (No Memory).

Returns an empty memory block before each episode and stores nothing afterward,
ensuring identical evaluation conditions alongside M1 - M4 on shuffled episode streams.
"""

from pathlib import Path
from base_memory import BaseMemoryModule


class NoMemory(BaseMemoryModule):
    """Control condition with zero cross-episode memory."""

    mode_name = "M0_no_memory"

    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        return "", []

    def update(self, episode: dict, steps: list[dict], score: dict) -> dict:
        return {"stored": False}

    def save(self, filepath: Path | str) -> None:
        pass

    def load(self, filepath: Path | str) -> None:
        pass