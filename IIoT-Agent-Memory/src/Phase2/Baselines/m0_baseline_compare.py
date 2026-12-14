"""
M0 Baseline Comparison Script (Phase 2).

Reads official evaluation metrics from *_summary.json, computes exact per-episode
distributions from *_stream.jsonl, formats percentage strings and relative
comparisons side-by-side, and exports a single clean table to
results/Phase2/baseline/m0_baseline_comparison.csv.
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd


def compute_stream_stds(stream_path: Path) -> dict:
    """Computes exact per-episode stds using the Phase 2 stream JSONL schema."""
    if not stream_path.exists():
        return {"tokens_std": 0.0, "steps_std": 0.0, "latency_std_s": 0.0}

    tokens_list, steps_list, latency_list = [], [], []

    with stream_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ep = json.loads(line)
            except json.JSONDecodeError:
                continue

            tot_tok = ep.get("tokens", {}).get("total_tokens")
            tool_cnt = ep.get("score", {}).get("tool_calls_count")
            elapsed = ep.get("time", {}).get("elapsed_sec")

            if tot_tok is not None:
                tokens_list.append(float(tot_tok))
            if tool_cnt is not None:
                steps_list.append(float(tool_cnt))
            if elapsed is not None:
                latency_list.append(float(elapsed))

    return {
        "tokens_std": round(float(np.std(tokens_list)), 1) if tokens_list else 0.0,
        "steps_std": round(float(np.std(steps_list)), 2) if steps_list else 0.0,
        "latency_std_s": round(float(np.std(latency_list)), 2) if latency_list else 0.0,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    baseline_dir = repo_root / "results" / "Phase2" / "baseline"

    models = [
        ("Llama-3.1-8B (M0)", "m0_llama3_1_8b_summary.json", "m0_llama3_1_8b_stream.jsonl"),
        ("Mistral-7B (M0)", "m0_mistral_7b_summary.json", "m0_mistral_7b_stream.jsonl"),
        ("Qwen3-8B (M0)", "m0_qwen3_8b_summary.json", "m0_qwen3_8b_stream.jsonl"),
    ]

    raw_rows = []

    for label, sum_name, stream_name in models:
        sum_path = baseline_dir / sum_name
        stream_path = baseline_dir / stream_name

        if not sum_path.exists():
            print(f"[Error] Missing summary file: {sum_path}")
            continue

        with sum_path.open("r", encoding="utf-8") as f:
            s = json.load(f)

        total_eps = int(s.get("total_episodes", 60))
        stds = compute_stream_stds(stream_path)

        raw_rows.append({
            "run": label,
            "model": s.get("model", "unknown"),
            "episodes": f"{s.get('solved_episodes', 0)}/{total_eps}",
            "solve_rate": float(s.get("overall_solve_rate_pct", 0.0)),
            "partial_score": float(s.get("mean_partial_score", 0.0)),
            "device_acc": float(s.get("device_accuracy_pct", 0.0)),
            "root_cause_acc": float(s.get("root_cause_accuracy_pct", 0.0)),
            "action_acc": float(s.get("action_accuracy_pct", 0.0)),
            "avg_tools": float(s.get("avg_tool_calls_per_episode", 0.0)),
            "steps_std": stds["steps_std"],
            "tokens_mean": float(s.get("total_tokens", 0)) / max(total_eps, 1),
            "tokens_std": stds["tokens_std"],
            "latency_mean": float(s.get("total_elapsed_sec", 0.0)) / max(total_eps, 1),
            "latency_std": stds["latency_std_s"],
            "failures": json.dumps(s.get("failure_modes", {})),
        })

    if not raw_rows:
        print("No summary files loaded.")
        return

    df = pd.DataFrame(raw_rows)

    # Identify top-performing reference model (highest solve rate, lowest tokens)
    ref = df.sort_values(by=["solve_rate", "tokens_mean"], ascending=[False, True]).iloc[0]

    # Build a clean, compact single-table DataFrame with explicit '%' symbols visible right away
    formatted = pd.DataFrame({
        "Run": df["run"],
        "Episodes": df["episodes"],
        "Solve Rate": df["solve_rate"].map(lambda v: f"{v:.2f}%"),
        "Solve vs Best": (df["solve_rate"] - ref["solve_rate"]).map(lambda d: f"{d:+.2f}%" if d != 0 else "0.00% (Best)"),
        "Partial Score": df["partial_score"].map(lambda v: f"{v:.3f}"),
        "Device Acc": df["device_acc"].map(lambda v: f"{v:.1f}%"),
        "Root Cause Acc": df["root_cause_acc"].map(lambda v: f"{v:.1f}%"),
        "Action Acc": df["action_acc"].map(lambda v: f"{v:.2f}%"),
        "Mean Tokens": df.apply(lambda r: f"{r['tokens_mean']:,.1f} ± {r['tokens_std']:,.1f}", axis=1),
        "Tokens vs Best": ((df["tokens_mean"] - ref["tokens_mean"]) / ref["tokens_mean"] * 100).map(
            lambda d: f"{d:+.1f}%" if abs(d) > 0.05 else "0.0% (Best)"
        ),
        "Mean Latency": df.apply(lambda r: f"{r['latency_mean']:.2f}s ± {r['latency_std']:.2f}s", axis=1),
        "Latency vs Best": ((df["latency_mean"] - ref["latency_mean"]) / ref["latency_mean"] * 100).map(
            lambda d: f"{d:+.1f}%" if abs(d) > 0.05 else "0.0% (Best)"
        ),
        "Avg Tools": df.apply(lambda r: f"{r['avg_tools']:.2f} ± {r['steps_std']:.2f}", axis=1),
        "Tools vs Best": ((df["avg_tools"] - ref["avg_tools"]) / ref["avg_tools"] * 100).map(
            lambda d: f"{d:+.1f}%" if abs(d) > 0.05 else "0.0%"
        ),
        "Failure Modes": df["failures"],
    })

    print("\n=== M0 BASELINE COMPARISON ===")
    print(formatted.to_string(index=False))

    out_file = baseline_dir / "m0_baseline_comparison.csv"
    formatted.to_csv(out_file, index=False)
    print(f"\nSaved single formatted comparison table to: {out_file}")


if __name__ == "__main__":
    main()