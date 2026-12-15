"""
Base interface for Phase 3 IIoT Agent Memory Mechanisms (M0 - M4).

All memory modules inherit from BaseMemoryModule so the ReAct episode runner
can swap M0, M1, M2, M3, and M4 cleanly without changing tool or scorer logic.
"""

from abc import ABC, abstractmethod
from pathlib import Path


class BaseMemoryModule(ABC):
    """Standard lifecycle interface for cross-episode memory in IIoT troubleshooting."""

    mode_name: str = "base"

    @abstractmethod
    def retrieve(self, episode_obs: dict) -> tuple[str, list[str]]:
        """
        Retrieve relevant past memory BEFORE an episode begins.

        Args:
            episode_obs: Initial safe observation from env.reset(episode)
                         (contains episode_id, device, category, alert, operator_notes).

        Returns:
            (formatted_prompt_block, retrieved_memory_ids)
        """

    @abstractmethod
    def update(
        self,
        episode: dict,
        steps: list[dict],
        score: dict,
    ) -> dict:
        """
        Update internal memory state AFTER an episode finishes and is scored.

        Returns:
            Metadata dictionary describing what was stored/updated (for logging).
        """

    @abstractmethod
    def save(self, filepath: Path | str) -> None:
        """Persist the current memory store to disk after every episode."""

    @abstractmethod
    def load(self, filepath: Path | str) -> None:
        """Reload a saved memory store from disk (supports crash-safe resume)."""