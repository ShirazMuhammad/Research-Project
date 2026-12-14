"""
Gate 2 Verification & Dataset Freeze Script (Phase 2).

Location: src/Phase2/Gate2/gate2_freeze_verify.py
Outputs:  results/Phase2/gate2/gate2_manifest.json
          results/Phase2/gate2/episodes_60_base_frozen.json (read-only snapshot)

Validates the 60-episode benchmark dataset (episodes_60_base.json), verifies
end-to-end stream execution and automatic scoring across all three M0 baseline
models in results/Phase2/baseline/, locks the dataset read-only, and archives
the Gate 2 freeze certificate in results/Phase2/gate2/.
"""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat


def find_repo_root(start_path: Path) -> Path:
    """Walks upward from the script location to find the IIoT-Agent-Memory project root."""
    for parent in [start_path, *start_path.parents]:
        if (parent / "results").is_dir() and (parent / "src").is_dir():
            return parent
    raise FileNotFoundError(f"Could not locate project root containing 'results' and 'src' above {start_path}")


def compute_sha256(filepath: Path) -> str:
    """Computes the SHA-256 cryptographic digest of a file."""
    hasher = hashlib.sha256()
    with filepath.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def find_dataset_file(repo_root: Path) -> Path:
    """Locates episodes_60_base.json anywhere inside the project root."""
    matches = [
        p for p in repo_root.rglob("episodes_60_base.json")
        if "gate2" not in [part.lower() for part in p.parts]
    ]
    if not matches:
        raise FileNotFoundError(f"Could not find 'episodes_60_base.json' under {repo_root}")
    return matches[0]


def validate_episodes_dataset(dataset_path: Path, expected_total: int = 60, expected_classes: int = 12) -> dict:
    """Validates schema integrity, fault class balance, and unique IDs across all 60 episodes."""
    with dataset_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    episodes = payload if isinstance(payload, list) else payload.get("episodes", [])
    if not isinstance(episodes, list):
        raise ValueError("Dataset JSON must be a list of episodes or contain an 'episodes' list.")

    errors = []
    episode_ids = []
    fault_counts = Counter()

    for idx, ep in enumerate(episodes, start=1):
        if not isinstance(ep, dict):
            errors.append(f"Item {idx} is not a JSON object.")
            continue

        ep_id = ep.get("episode_id")
        if not ep_id:
            errors.append(f"Item {idx} is missing 'episode_id'.")
        else:
            episode_ids.append(ep_id)

        gt = ep.get("ground_truth", {}) if isinstance(ep.get("ground_truth"), dict) else {}
        fault = (
            ep.get("fault_class")
            or gt.get("root_cause")
            or (ep_id.rsplit("_occ", 1)[0] if ep_id and "_occ" in ep_id else "unknown")
        )
        fault_counts[fault] += 1

        if not ep.get("device") and not gt.get("device"):
            errors.append(f"{ep_id}: missing 'device'.")
        if not gt.get("root_cause") or not gt.get("correct_action"):
            errors.append(f"{ep_id}: incomplete 'ground_truth' (requires root_cause & correct_action).")

    unique_ids = len(set(episode_ids))
    if len(episodes) != expected_total:
        errors.append(f"Expected {expected_total} episodes, found {len(episodes)}.")
    if unique_ids != expected_total:
        errors.append(f"Expected {expected_total} unique episode_ids, found {unique_ids}.")
    if len(fault_counts) != expected_classes:
        errors.append(f"Expected {expected_classes} fault classes, found {len(fault_counts)}.")

    imbalanced = {k: v for k, v in fault_counts.items() if v != (expected_total // expected_classes)}
    if imbalanced:
        errors.append(
            f"Fault class imbalance detected (expected {expected_total // expected_classes} each): {imbalanced}"
        )

    if errors:
        raise ValueError("Dataset validation failed:\n  - " + "\n  - ".join(errors))

    return {
        "source_path": str(dataset_path),
        "total_episodes": len(episodes),
        "unique_episode_ids": unique_ids,
        "num_fault_classes": len(fault_counts),
        "episodes_per_class": dict(sorted(fault_counts.items())),
    }


def verify_baseline_streams(baseline_dir: Path, expected_total: int = 60) -> list[dict]:
    """Verifies that all 3 baseline models completed 60/60 episodes and scored automatically."""
    runs = [
        ("llama3.1:8b", "m0_llama3_1_8b_stream.jsonl", "m0_llama3_1_8b_summary.json"),
        ("mistral:7b", "m0_mistral_7b_stream.jsonl", "m0_mistral_7b_summary.json"),
        ("qwen3:8b", "m0_qwen3_8b_stream.jsonl", "m0_qwen3_8b_summary.json"),
    ]

    verified_runs = []

    for model_name, stream_file, summary_file in runs:
        stream_path = baseline_dir / stream_file
        summary_path = baseline_dir / summary_file

        if not stream_path.exists() or not summary_path.exists():
            raise FileNotFoundError(f"Missing baseline output(s) for {model_name} in {baseline_dir}")

        stream_ids = []
        with stream_path.open("r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as err:
                    raise ValueError(f"Corrupted JSON on line {line_num} of {stream_file}: {err}") from err
                stream_ids.append(rec.get("episode_id"))

        with summary_path.open("r", encoding="utf-8") as f:
            summary = json.load(f)

        if len(stream_ids) != expected_total or len(set(stream_ids)) != expected_total:
            raise ValueError(f"{stream_file}: expected {expected_total} unique episodes, found {len(set(stream_ids))}")

        if int(summary.get("total_episodes", 0)) != expected_total:
            raise ValueError(f"{summary_file}: summary total_episodes != {expected_total}")

        verified_runs.append({
            "model": model_name,
            "stream_file": stream_file,
            "summary_file": summary_file,
            "completed_episodes": len(stream_ids),
            "solved_episodes": int(summary.get("solved_episodes", 0)),
            "solve_rate_pct": float(summary.get("overall_solve_rate_pct", 0.0)),
            "mean_partial_score": float(summary.get("mean_partial_score", 0.0)),
            "stream_sha256": compute_sha256(stream_path),
            "summary_sha256": compute_sha256(summary_path),
        })

    return verified_runs


def set_file_readonly(filepath: Path) -> None:
    """Marks a file read-only on disk to prevent accidental edits."""
    current_mode = filepath.stat().st_mode
    readonly_mode = current_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    os.chmod(filepath, readonly_mode)


def main() -> None:
    repo_root = find_repo_root(Path(__file__).resolve())
    baseline_dir = repo_root / "results" / "Phase2" / "baseline"
    gate2_results_dir = repo_root / "results" / "Phase2" / "gate2"
    gate2_results_dir.mkdir(parents=True, exist_ok=True)

    print("=== GATE 2: DATASET VALIDATION & FREEZE ===")
    print(f"[INFO] Project root: {repo_root}")

    # 1. Validate the 60-episode benchmark dataset
    dataset_path = find_dataset_file(repo_root)
    dataset_stats = validate_episodes_dataset(dataset_path, expected_total=60, expected_classes=12)
    dataset_hash = compute_sha256(dataset_path)
    print(f"[PASS] Dataset validated: {dataset_stats['total_episodes']} episodes across {dataset_stats['num_fault_classes']} fault classes.")
    print(f"[PASS] Dataset SHA-256: {dataset_hash}")

    # 2. Verify end-to-end execution and automatic scoring across all 3 baseline runs
    verified_runs = verify_baseline_streams(baseline_dir, expected_total=60)
    for r in verified_runs:
        print(
            f"[PASS] {r['model']:12s} | {r['completed_episodes']}/60 completed | "
            f"Solve Rate: {r['solve_rate_pct']:.2f}% | Partial Score: {r['mean_partial_score']:.3f}"
        )

    # 3. Freeze original dataset and archive a read-only snapshot in results/Phase2/gate2/
    frozen_snapshot_path = gate2_results_dir / "episodes_60_base_frozen.json"
    if frozen_snapshot_path.exists():
        os.chmod(frozen_snapshot_path, stat.S_IWRITE)
    shutil.copy2(dataset_path, frozen_snapshot_path)

    set_file_readonly(dataset_path)
    set_file_readonly(frozen_snapshot_path)
    print(f"[PASS] Locked '{dataset_path.name}' and archived read-only snapshot in: {frozen_snapshot_path}")

    # 4. Write official Gate 2 manifest certificate in results/Phase2/gate2/
    manifest = {
        "gate": "Gate 2 - Frozen 60-Episode Dataset & End-to-End Baseline Verification",
        "status": "PASSED",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "fallback_triggered": False,
        "dataset": {
            "filename": dataset_path.name,
            "frozen_snapshot": str(frozen_snapshot_path),
            "sha256": dataset_hash,
            **dataset_stats,
        },
        "baseline_runs": verified_runs,
    }

    manifest_path = gate2_results_dir / "gate2_manifest.json"
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"[PASS] Gate 2 manifest saved to: {manifest_path}")
    print("\nGate 2 is complete and locked. Ready to proceed to Phase 2 Memory runs.")


if __name__ == "__main__":
    main()