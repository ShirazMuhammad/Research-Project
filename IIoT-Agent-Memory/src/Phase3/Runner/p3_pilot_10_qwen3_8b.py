"""
Phase 3 Step 7: 10-Episode Pilot Across All Five Memory Conditions (M0 - M4).

Runs M0, M1, M2, M3, and M4 on the first 10 episodes of `episodes_60_order_1.json`
using `qwen3:8b` to verify retrieval logging, memory store persistence, token budgets,
and bug-free end-to-end execution before launching the full 60-episode Gate 3 run.
"""

import json
from pathlib import Path
from p3_episode_runner import run_condition

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PILOT_MODEL = "qwen3:8b"
PILOT_EPISODES = 10
MEMORY_CONDITIONS = ["m0", "m1", "m2", "m3", "m4"]


def main() -> None:
    dataset_path = PROJECT_ROOT / "data" / "Frozen Dataset" / "episodes_60_order_1.json"
    pilot_dir = PROJECT_ROOT / "results" / "Phase3" / "pilot" / PILOT_MODEL.replace(":", "_").replace(".", "_")
    pilot_dir.mkdir(parents=True, exist_ok=True)

    summaries: list[dict] = []
    for mem_key in MEMORY_CONDITIONS:
        summary = run_condition(
            model_name=PILOT_MODEL,
            memory_key=mem_key,
            dataset_path=dataset_path,
            output_dir=pilot_dir,
            max_episodes=PILOT_EPISODES,
            prefix="pilot10_",
        )
        summaries.append(summary)

    report_path = pilot_dir / "pilot10_summary_report.json"
    report_path.write_text(json.dumps(summaries, indent=2), encoding="utf-8")

    print("\n" + "=" * 82)
    print(f"PHASE 3 PILOT COMPLETE ({PILOT_EPISODES} Episodes | Model: {PILOT_MODEL} | Order 1)")
    print("=" * 82)
    header = f"{'Condition':<26} | {'Solved':<8} | {'Solve %':<8} | {'Avg Tools':<9} | {'Total Tokens':<12} | {'Time (s)':<8}"
    print(header)
    print("-" * len(header))
    for s in summaries:
        solved_str = f"{s['solved_episodes']}/{s['total_episodes']}"
        print(
            f"{s['mode']:<26} | {solved_str:<8} | {s['overall_solve_rate_pct']:>6.2f}% | "
            f"{s['avg_tool_calls_per_episode']:>9.2f} | {s['total_tokens']:>12,} | {s['total_elapsed_sec']:>8.2f}"
        )
    print(f"\nPilot summary saved to: {report_path}")


if __name__ == "__main__":
    main()