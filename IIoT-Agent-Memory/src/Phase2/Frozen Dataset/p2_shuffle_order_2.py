import json
import random
from pathlib import Path

# Fixed shuffle seed for Order 2 (do not alter after freezing)
SHUFFLE_SEED = 202
ORDER_INDEX = 2


def create_shuffled_order(episodes: list[dict], seed: int) -> list[dict]:
    """Return a deterministically shuffled copy of the frozen 60-episode list."""
    shuffled = list(episodes)
    random.Random(seed).shuffle(shuffled)
    return shuffled


def main():
    # Resolve project root from src/Phase2/Frozen Dataset/
    project_root = Path(__file__).resolve().parents[3]
    frozen_dir = project_root / "data" / "Frozen Dataset"
    base_file = frozen_dir / "episodes_60_base.json"
    out_file = frozen_dir / f"episodes_60_order_{ORDER_INDEX}.json"

    # Load validated base episodes and write immutable shuffled order
    base_episodes = json.loads(base_file.read_text(encoding="utf-8"))
    ordered_episodes = create_shuffled_order(base_episodes, seed=SHUFFLE_SEED)
    out_file.write_text(json.dumps(ordered_episodes, indent=2), encoding="utf-8")

    print(f"=== Frozen Order {ORDER_INDEX} (seed={SHUFFLE_SEED}) ===")
    print(f"  Episodes count : {len(ordered_episodes)}")
    print(f"  First 3 IDs    : {[ep['episode_id'] for ep in ordered_episodes[:3]]}")
    print(f"  Saved to       -> {out_file}")


if __name__ == "__main__":
    main()