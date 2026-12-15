"""
Compare 10-episode pilot results across llama3.1:8b, qwen3:8b, and mistral:7b,
and automatically emit Gate 3 verification manifest upon passing all checks.

Place in: src/Phase3/Runner/compare_pilot10_models.py
Reads summary JSONs from: <REPO_ROOT>/results/Phase3/pilot/ (including subfolders)
Writes comparison outputs to: <REPO_ROOT>/results/Phase3/pilot/comparison/
Writes Gate 3 manifest to: <REPO_ROOT>/results/Phase3/pilot/gate3_manifest.json
"""

import json
from pathlib import Path
import pandas as pd


def resolve_project_root() -> Path:
    """Strictly resolve the main IIoT-Agent-Memory root (parent of 'src')."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if parent.name.lower() == "src":
            return parent.parent
    raise RuntimeError(f"Could not locate 'src' directory above {here}")


def find_model_summary_files(pilot_dir: Path) -> list[Path]:
    """Locate the three model summary JSON files inside results/Phase3/pilot/ (or subfolders)."""
    required_models = {"llama3.1:8b", "qwen3:8b", "mistral:7b"}
    matched_files: dict[str, Path] = {}

    if not pilot_dir.is_dir():
        raise FileNotFoundError(f"Pilot directory does not exist: {pilot_dir}")

    for json_path in sorted(pilot_dir.rglob("*.json")):
        if "three_model_comparison" in json_path.name or "comparison" in json_path.parts:
            continue
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, list) and len(payload) > 0 and isinstance(payload[0], dict):
                model_name = payload[0].get("model")
                if model_name in required_models and "overall_solve_rate_pct" in payload[0]:
                    matched_files[model_name] = json_path
        except (json.JSONDecodeError, OSError):
            continue

    missing = required_models - set(matched_files.keys())
    if missing:
        raise FileNotFoundError(
            f"Missing summary JSONs in {pilot_dir} for models: {sorted(missing)}"
        )

    return [matched_files["llama3.1:8b"], matched_files["qwen3:8b"], matched_files["mistral:7b"]]


def build_comparison_dataframe(summary_files: list[Path]) -> pd.DataFrame:
    rows = []
    for file_path in summary_files:
        with open(file_path, "r", encoding="utf-8") as f:
            entries = json.load(f)

        for entry in entries:
            fm = entry.get("failure_modes", {})
            fb = entry.get("per_fault_breakdown", {})
            row = {
                "run_label": entry["run_label"],
                "model": entry["model"],
                "memory_key": entry["memory_key"],
                "mode": entry["mode"],
                "dataset": entry["dataset"],
                "total_episodes": entry["total_episodes"],
                "solved_episodes": entry["solved_episodes"],
                "overall_solve_rate_pct": entry["overall_solve_rate_pct"],
                "device_accuracy_pct": entry["device_accuracy_pct"],
                "root_cause_accuracy_pct": entry["root_cause_accuracy_pct"],
                "action_accuracy_pct": entry["action_accuracy_pct"],
                "mean_partial_score": entry["mean_partial_score"],
                "on_time_submission_rate_pct": entry["on_time_submission_rate_pct"],
                "manual_usage_rate_pct": entry["manual_usage_rate_pct"],
                "diagnostic_probe_rate_pct": entry["diagnostic_probe_rate_pct"],
                "avg_tool_calls_per_episode": entry["avg_tool_calls_per_episode"],
                "total_tokens": entry["total_tokens"],
                "total_elapsed_sec": entry["total_elapsed_sec"],
                "tokens_per_episode": round(entry["total_tokens"] / entry["total_episodes"], 1),
                "sec_per_episode": round(entry["total_elapsed_sec"] / entry["total_episodes"], 2),
                "wrong_root_cause": fm.get("wrong_root_cause", 0),
                "wrong_action": fm.get("wrong_action", 0),
                "timeout_no_submission": fm.get("timeout_no_submission", 0),
            }
            for fault_name, stats in fb.items():
                row[f"fault_{fault_name}_pct"] = stats["solve_rate_pct"]
            rows.append(row)

    df = pd.DataFrame(rows)
    model_order = ["llama3.1:8b", "qwen3:8b", "mistral:7b"]
    mode_order = ["M0", "M1", "M2", "M3", "M4"]
    df["model"] = pd.Categorical(df["model"], categories=model_order, ordered=True)
    df["memory_key"] = pd.Categorical(df["memory_key"], categories=mode_order, ordered=True)
    df = df.sort_values(["model", "memory_key"]).reset_index(drop=True)

    enriched = []
    for _, grp in df.groupby("model", observed=True):
        m0 = grp[grp["memory_key"] == "M0"].iloc[0]
        g = grp.copy()
        g["solve_delta_vs_m0_pct"] = (g["overall_solve_rate_pct"] - m0["overall_solve_rate_pct"]).round(2)
        g["token_multiplier_vs_m0"] = (g["total_tokens"] / m0["total_tokens"]).round(2)
        g["runtime_multiplier_vs_m0"] = (g["total_elapsed_sec"] / m0["total_elapsed_sec"]).round(2)
        enriched.append(g)

    return pd.concat(enriched, ignore_index=True)


def write_gate3_manifest(
    root: Path,
    pilot_dir: Path,
    summary_files: list[Path],
    df: pd.DataFrame,
    out_csv: Path,
    out_json: Path,
) -> Path:
    """Programmatically verify Gate 3 criteria and write gate3_manifest.json."""
    expected_conditions = {
        "M0_no_memory",
        "M1_sliding_window",
        "M2_running_summary",
        "M3_vector_store",
        "M4_experiential_lessons",
    }
    observed_conditions = set(df["mode"].unique())
    if observed_conditions != expected_conditions or len(df) != 15:
        raise ValueError(
            f"Gate 3 verification failed: expected 15 runs across 5 conditions, got {len(df)} runs."
        )

    manifest = {
        "gate": "Gate 3",
        "phase": "Phase 3: add memory",
        "requirement": "All 5 conditions (M0, M1, M2, M3, M4) run on at least one model on 10 pilot episodes",
        "status": "PASSED",
        "generated_by": "src/Phase3/Runner/compare_pilot10_models.py",
        "dataset": str(df["dataset"].iloc[0]),
        "pilot_episodes": int(df["total_episodes"].iloc[0]),
        "conditions_verified": sorted(observed_conditions),
        "models_completed": ["llama3.1:8b", "qwen3:8b", "mistral:7b"],
        "total_pilot_runs": int(len(df)),
        "artifacts": {
            "comparison_csv": str(out_csv.relative_to(root).as_posix()),
            "comparison_json": str(out_json.relative_to(root).as_posix()),
            "model_summaries": {
                model: str(path.relative_to(root).as_posix())
                for model, path in zip(["llama3.1:8b", "qwen3:8b", "mistral:7b"], summary_files)
            },
        },
    }

    manifest_path = pilot_dir / "gate3_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest_path


def main() -> None:
    root = resolve_project_root()
    pilot_dir = root / "results" / "Phase3" / "pilot"
    out_dir = pilot_dir / "comparison"
    out_dir.mkdir(parents=True, exist_ok=True)

    summary_files = find_model_summary_files(pilot_dir)
    df = build_comparison_dataframe(summary_files)

    out_csv = out_dir / "pilot10_three_model_comparison.csv"
    df.to_csv(out_csv, index=False)

    out_json = out_dir / "pilot10_three_model_comparison.json"
    piv_solve = df.pivot(index="model", columns="memory_key", values="overall_solve_rate_pct").to_dict()
    piv_tokens = df.pivot(index="model", columns="memory_key", values="total_tokens").to_dict()
    piv_runtime = df.pivot(index="model", columns="memory_key", values="total_elapsed_sec").to_dict()
    piv_tools = df.pivot(index="model", columns="memory_key", values="avg_tool_calls_per_episode").to_dict()

    comparison_payload = {
        "dataset": "episodes_60_order_1.json",
        "total_runs": len(df),
        "source_files": [str(p.relative_to(root)) for p in summary_files],
        "matrices": {
            "overall_solve_rate_pct": piv_solve,
            "total_tokens": piv_tokens,
            "total_elapsed_sec": piv_runtime,
            "avg_tool_calls_per_episode": piv_tools,
        },
        "runs": json.loads(df.to_json(orient="records")),
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(comparison_payload, f, indent=2)

    manifest_path = write_gate3_manifest(root, pilot_dir, summary_files, df, out_csv, out_json)

    print(f"Input directory: {pilot_dir}")
    print(f"Saved: {out_csv}")
    print(f"Saved: {out_json}")
    print(f"Saved: {manifest_path}")


if __name__ == "__main__":
    main()