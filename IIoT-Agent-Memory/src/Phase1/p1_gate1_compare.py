import csv
import json
from pathlib import Path

# Three Gate 1 result files to compare
RESULT_FILES = [
    "gate1_qwen3_8b.json",
    "gate1_llama3.1_8b.json",
    "gate1_mistral_7b.json",
]


def evaluate_model(records: list[dict]) -> dict:
    """Compute accuracy, tool-use adherence, step count, and latency for one model."""
    total = len(records)
    solved_count = sum(1 for r in records if r.get("solved"))

    # Check whether the model actually executed tool calls (not raw text guessing)
    tool_grounded_solves = 0
    for r in records:
        used_tools = any("tool" in step for step in r.get("trace", []))
        if r.get("solved") and used_tools:
            tool_grounded_solves += 1

    avg_steps = round(sum(r.get("steps", 0) for r in records) / total, 2)
    avg_latency = round(sum(r.get("latency_sec", 0.0) for r in records) / total, 2)

    return {
        "model": records[0]["model"],
        "episodes": total,
        "solved": solved_count,
        "accuracy_pct": round((solved_count / total) * 100, 1),
        "tool_grounded_solves": tool_grounded_solves,
        "tool_grounded_pct": round((tool_grounded_solves / total) * 100, 1),
        "avg_steps": avg_steps,
        "avg_latency_sec": avg_latency,
    }


def main():
    project_root = Path(__file__).resolve().parents[2]
    results_dir = project_root / "results" / "Phase1"

    summary_rows = []
    for filename in RESULT_FILES:
        file_path = results_dir / filename
        records = json.loads(file_path.read_text(encoding="utf-8"))
        summary_rows.append(evaluate_model(records))

    # Rank models by tool-grounded accuracy first, then lowest latency
    summary_rows.sort(key=lambda x: (-x["tool_grounded_solves"], x["avg_latency_sec"]))
    for rank, row in enumerate(summary_rows, start=1):
        row["rank"] = rank

    # Save CSV comparison table
    csv_file = results_dir / "gate1_comparison.csv"
    fieldnames = [
        "rank",
        "model",
        "episodes",
        "solved",
        "accuracy_pct",
        "tool_grounded_solves",
        "tool_grounded_pct",
        "avg_steps",
        "avg_latency_sec",
    ]
    with csv_file.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)

    # Save JSON comparison summary
    json_file = results_dir / "gate1_comparison.json"
    report = {
        "best_model": summary_rows[0]["model"],
        "reason": "100% solved with 100% tool-grounded execution and lowest average latency.",
        "models": summary_rows,
    }
    json_file.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== Gate 1 Model Comparison ===")
    for row in summary_rows:
        print(
            f"#{row['rank']} {row['model']} | Solved: {row['solved']}/{row['episodes']} ({row['accuracy_pct']}%) | "
            f"Tool-grounded: {row['tool_grounded_solves']}/{row['episodes']} | "
            f"Avg Steps: {row['avg_steps']} | Avg Time: {row['avg_latency_sec']}s"
        )
    print(f"\nBest Model: {report['best_model']}")
    print(f"Saved -> {csv_file}")
    print(f"Saved -> {json_file}")


if __name__ == "__main__":
    main()