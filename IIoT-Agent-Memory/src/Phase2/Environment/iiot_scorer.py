import json
from collections import Counter
from pathlib import Path


def _normalize(value: str | None) -> str:
    """Normalize string fields (case-insensitive, stripped, spaces/hyphens unified to underscores)."""
    if not value:
        return ""
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def score_episode(
    episode: dict,
    submission: dict | None,
    tool_trace: list[dict] | None = None,
    timed_out: bool = False,
) -> dict:
    """
    Compare a single episode's submitted diagnosis against its ground truth.

    Metrics computed per episode:
      - device_correct      : exact match on target device name
      - root_cause_correct  : exact match on canonical root_cause
      - action_correct      : exact match on canonical correct_action
      - partial_score       : weighted score (0.20 device + 0.40 root_cause + 0.40 action)
      - episode_solved      : True iff device, root_cause, AND action all match
      - manual_consulted    : True if search_manual was called at least once
      - diagnostic_ran      : True if run_diagnostic was called at least once
      - tool_calls_count    : total tool calls made in the episode
    """
    gt = episode.get("ground_truth", {})
    gt_device = gt.get("device", "").strip()
    gt_cause = gt.get("root_cause", "").strip()
    gt_action = gt.get("correct_action", "").strip()

    trace = tool_trace or []
    called_tools = [step.get("tool", "") for step in trace]

    if not submission or timed_out:
        return {
            "episode_id": episode.get("episode_id", ""),
            "category": episode.get("category", ""),
            "submitted": submission or None,
            "ground_truth": gt,
            "submitted_on_time": False,
            "device_correct": False,
            "root_cause_correct": False,
            "action_correct": False,
            "partial_score": 0.0,
            "episode_solved": False,
            "manual_consulted": "search_manual" in called_tools,
            "diagnostic_ran": "run_diagnostic" in called_tools,
            "tool_calls_count": len(trace),
        }

    sub_device = str(submission.get("device", "")).strip()
    sub_cause = str(submission.get("root_cause", "")).strip()
    sub_action = str(submission.get("action", "")).strip()

    device_ok = sub_device.lower() == gt_device.lower()
    cause_ok = _normalize(sub_cause) == _normalize(gt_cause)
    action_ok = _normalize(sub_action) == _normalize(gt_action)

    partial_score = round(
        (0.20 if device_ok else 0.0)
        + (0.40 if cause_ok else 0.0)
        + (0.40 if action_ok else 0.0),
        4,
    )
    solved = bool(device_ok and cause_ok and action_ok)

    return {
        "episode_id": episode.get("episode_id", ""),
        "category": episode.get("category", ""),
        "submitted": {
            "device": sub_device,
            "root_cause": sub_cause,
            "action": sub_action,
        },
        "ground_truth": gt,
        "submitted_on_time": True,
        "device_correct": device_ok,
        "root_cause_correct": cause_ok,
        "action_correct": action_ok,
        "partial_score": partial_score,
        "episode_solved": solved,
        "manual_consulted": "search_manual" in called_tools,
        "diagnostic_ran": "run_diagnostic" in called_tools,
        "tool_calls_count": len(trace),
    }


def score_run(episode_results: list[dict], run_label: str = "run") -> dict:
    """
    Aggregate per-episode scores across a full 60-episode run into thesis-ready metrics.
    """
    total = len(episode_results)
    if total == 0:
        return {"run_label": run_label, "total_episodes": 0}

    solved_count = sum(1 for r in episode_results if r["episode_solved"])
    device_count = sum(1 for r in episode_results if r["device_correct"])
    cause_count = sum(1 for r in episode_results if r["root_cause_correct"])
    action_count = sum(1 for r in episode_results if r["action_correct"])
    on_time_count = sum(1 for r in episode_results if r["submitted_on_time"])
    manual_count = sum(1 for r in episode_results if r["manual_consulted"])
    diag_count = sum(1 for r in episode_results if r["diagnostic_ran"])

    avg_partial = sum(r["partial_score"] for r in episode_results) / total
    avg_tools = sum(r["tool_calls_count"] for r in episode_results) / total

    # Per-fault breakdown (accuracy by ground-truth root_cause)
    by_fault: dict[str, dict] = {}
    for r in episode_results:
        rc = r["ground_truth"].get("root_cause", "unknown")
        if rc not in by_fault:
            by_fault[rc] = {"total": 0, "solved": 0, "root_cause_correct": 0, "action_correct": 0}
        by_fault[rc]["total"] += 1
        by_fault[rc]["solved"] += int(r["episode_solved"])
        by_fault[rc]["root_cause_correct"] += int(r["root_cause_correct"])
        by_fault[rc]["action_correct"] += int(r["action_correct"])

    for rc, stats in by_fault.items():
        n = stats["total"]
        stats["solve_rate_pct"] = round(100.0 * stats["solved"] / n, 2)

    # Error breakdown on failed episodes
    failure_modes = Counter()
    for r in episode_results:
        if not r["submitted_on_time"]:
            failure_modes["timeout_no_submission"] += 1
        elif not r["episode_solved"]:
            if not r["device_correct"]:
                failure_modes["wrong_device"] += 1
            if not r["root_cause_correct"]:
                failure_modes["wrong_root_cause"] += 1
            if not r["action_correct"]:
                failure_modes["wrong_action"] += 1

    return {
        "run_label": run_label,
        "total_episodes": total,
        "overall_solve_rate_pct": round(100.0 * solved_count / total, 2),
        "solved_episodes": solved_count,
        "device_accuracy_pct": round(100.0 * device_count / total, 2),
        "root_cause_accuracy_pct": round(100.0 * cause_count / total, 2),
        "action_accuracy_pct": round(100.0 * action_count / total, 2),
        "mean_partial_score": round(avg_partial, 4),
        "on_time_submission_rate_pct": round(100.0 * on_time_count / total, 2),
        "manual_usage_rate_pct": round(100.0 * manual_count / total, 2),
        "diagnostic_probe_rate_pct": round(100.0 * diag_count / total, 2),
        "avg_tool_calls_per_episode": round(avg_tools, 2),
        "failure_modes": dict(failure_modes),
        "per_fault_breakdown": by_fault,
    }


# ----------------------------------------------------------------------
# Quick self-test verifying exact match, partial match, and timeout cases
# ----------------------------------------------------------------------
def main() -> None:
    project_root = Path(__file__).resolve().parents[3]
    episodes_path = project_root / "data" / "Frozen Dataset" / "episodes_60_base.json"
    episodes = json.loads(episodes_path.read_text(encoding="utf-8"))

    # Case 1: Exact match
    r1 = score_episode(
        episodes[0],
        submission={
            "device": "Motor-B01",
            "root_cause": "bearing_wear",
            "action": "replace_bearings_and_realign_shaft",
        },
        tool_trace=[
            {"tool": "get_alarm_log"},
            {"tool": "search_manual"},
            {"tool": "run_diagnostic"},
            {"tool": "submit_diagnosis"},
        ],
    )

    # Case 2: Right device & root cause, wrong action
    r2 = score_episode(
        episodes[1],
        submission={
            "device": "Pump-D01",
            "root_cause": "overheating_pump",
            "action": "restart_pump_controller",
        },
        tool_trace=[
            {"tool": "read_sensor"},
            {"tool": "submit_diagnosis"},
        ],
    )

    # Case 3: Agent timed out without calling submit_diagnosis
    r3 = score_episode(
        episodes[2],
        submission=None,
        tool_trace=[{"tool": "read_sensor"}],
        timed_out=True,
    )

    summary = score_run([r1, r2, r3], run_label="scorer_self_test")
    print("=== Automatic Scorer Self-Test ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()