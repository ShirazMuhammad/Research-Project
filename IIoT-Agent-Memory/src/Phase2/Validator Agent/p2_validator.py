import importlib.util
import json
from collections import Counter
from pathlib import Path


def _load_module_from_path(module_name: str, file_path: Path):
    """Dynamically load a Python module from a path (handles folder names with spaces)."""
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_episode(episode: dict, fault_spec: dict) -> tuple[bool, list[str]]:
    """
    Validate a single IIoT episode against its fault specification in config/faults.json.
    Returns (is_valid, list_of_rejection_reasons).
    """
    reasons = []
    root_cause = fault_spec["root_cause"]

    # 1. Fixed JSON schema check
    required_keys = {
        "episode_id",
        "device",
        "category",
        "alert",
        "timestamps",
        "sensors",
        "units",
        "alarm_logs",
        "operator_notes",
        "diagnostic_probe",
        "ground_truth",
    }
    missing = required_keys - set(episode.keys())
    if missing:
        reasons.append(f"missing_schema_keys:{sorted(missing)}")
        return False, reasons

    # 2. Ground-truth consistency check
    gt = episode.get("ground_truth", {})
    if gt.get("root_cause") != root_cause or gt.get("correct_action") != fault_spec["correct_action"]:
        reasons.append("ground_truth_mismatch")

    # 3. Sensor time-series checks (length, physical bounds, direction, and fault_ranges)
    sensors = episode.get("sensors", {})
    expected_metrics = set(fault_spec["fault_ranges"].keys())
    if set(sensors.keys()) != expected_metrics:
        reasons.append(f"sensor_metric_mismatch:expected_{sorted(expected_metrics)}_got_{sorted(sensors.keys())}")
        return False, reasons

    for metric, fault_bounds in fault_spec["fault_ranges"].items():
        series = sensors.get(metric, [])
        if not isinstance(series, list) or len(series) != 8:
            reasons.append(f"invalid_series_length:{metric}")
            continue

        # Lower physical bounds check
        min_val = min(series)
        if metric == "latency_ms" and min_val < 1.0:
            reasons.append(f"negative_or_sub1ms_latency:{min_val}")
        elif metric not in ("temperature_c", "ambient_ref_c") and min_val < 0.0:
            reasons.append(f"negative_physical_value:{metric}={min_val}")

        # Final reading must land inside fault_ranges (with tiny float tolerance)
        f_low, f_high = float(fault_bounds[0]), float(fault_bounds[1])
        final_val = float(series[-1])
        if not (f_low - 1e-3 <= final_val <= f_high + 1e-3):
            reasons.append(f"final_value_out_of_fault_range:{metric}={final_val}_not_in_[{f_low},{f_high}]")

        # Direction check relative to normal_ranges
        n_low, n_high = float(fault_spec["normal_ranges"][metric][0]), float(fault_spec["normal_ranges"][metric][1])
        start_val = float(series[0])
        if f_low > n_high:
            # Fault requires upward movement (e.g., high vibration, high temperature, high latency)
            if final_val <= start_val or final_val <= n_high:
                reasons.append(f"wrong_direction_expected_increase:{metric}:{start_val}->{final_val}")
        elif f_high < n_low:
            # Fault requires downward movement (e.g., low flow, low suction pressure, voltage sag)
            if final_val >= start_val or final_val >= n_low:
                reasons.append(f"wrong_direction_expected_decrease:{metric}:{start_val}->{final_val}")

    # 4. Alarm consistency check
    alarm_logs = episode.get("alarm_logs", [])
    expected_codes = fault_spec["alarm_codes"]
    logged_codes = [entry.get("code") for entry in alarm_logs if isinstance(entry, dict)]
    if logged_codes != expected_codes:
        reasons.append(f"alarm_code_mismatch:expected_{expected_codes}_got_{logged_codes}")
    if any(entry.get("device") != episode.get("device") for entry in alarm_logs if isinstance(entry, dict)):
        reasons.append("alarm_device_mismatch")
    if expected_codes and expected_codes[0] not in str(episode.get("alert", "")):
        reasons.append("alert_header_mismatch")

    # 5. Label leakage check in operator_notes
    note_lower = str(episode.get("operator_notes", "")).lower()
    if root_cause.lower() in note_lower:
        reasons.append(f"label_leak_in_operator_note:{root_cause}")

    return len(reasons) == 0, reasons


def validate_and_repair_dataset(
    episodes: list[dict],
    fault_map: dict[str, dict],
    designer_mod,
    sensor_mod,
    max_retries: int = 3,
    base_seed: int = 500,
) -> tuple[list[dict], dict]:
    """
    Validate a list of episodes, regenerate any rejected episodes up to max_retries,
    and return (validated_episodes, validation_summary).
    """
    validated_episodes = []
    rejection_reasons_counter = Counter()
    total_rejected_attempts = 0
    regenerated_episodes_count = 0
    rejection_events = []

    for idx, ep in enumerate(episodes, start=1):
        root_cause = ep.get("ground_truth", {}).get("root_cause", "")
        fault_spec = fault_map[root_cause]
        current_ep = ep
        was_rejected = False

        for attempt in range(max_retries + 1):
            is_valid, reasons = validate_episode(current_ep, fault_spec)
            if is_valid:
                if was_rejected:
                    regenerated_episodes_count += 1
                validated_episodes.append(current_ep)
                break

            # Record rejection and reasons
            was_rejected = True
            total_rejected_attempts += 1
            for r in reasons:
                rejection_reasons_counter[r] += 1
            rejection_events.append({
                "episode_id": current_ep.get("episode_id", f"ep_{idx}"),
                "attempt": attempt + 1,
                "reasons": reasons,
            })

            if attempt < max_retries:
                regen_seed = base_seed + idx * 100 + attempt
                occ_num = int(current_ep.get("episode_id", "occ01").split("occ")[-1]) if "occ" in current_ep.get("episode_id", "") else 1
                new_scenario = designer_mod.design_fault_scenario(
                    fault_spec=fault_spec,
                    occurrence_idx=occ_num,
                    seed=regen_seed,
                )
                current_ep = sensor_mod.generate_episode_from_scenario(
                    scenario=new_scenario,
                    fault_spec=fault_spec,
                    seed=regen_seed + 50,
                )
            else:
                raise RuntimeError(
                    f"Episode {current_ep.get('episode_id')} failed validation after {max_retries} retries: {reasons}"
                )

    summary = {
        "total_episodes": len(validated_episodes),
        "passed_first_try": len(validated_episodes) - regenerated_episodes_count,
        "regenerated_and_passed": regenerated_episodes_count,
        "total_rejected_attempts": total_rejected_attempts,
        "rejection_reasons_breakdown": dict(rejection_reasons_counter),
        "rejection_events": rejection_events,
    }
    return validated_episodes, summary


def main():
    project_root = Path(__file__).resolve().parents[3]
    config_path = project_root / "config" / "faults.json"
    out_dir = project_root / "data" / "Validator Agent"
    out_dir.mkdir(parents=True, exist_ok=True)

    fault_map = {
        f["root_cause"]: f
        for f in json.loads(config_path.read_text(encoding="utf-8"))["faults"]
    }

    models = ["llama3.1_8b", "mistral_7b", "qwen3_8b"]

    for model_tag in models:
        input_episodes_path = (
            project_root / "data" / "Sensor Agent" / f"sensor_episodes_{model_tag}.json"
        )
        designer_mod = _load_module_from_path(
            f"p2_fault_designer_{model_tag}",
            project_root / "src" / "Phase2" / "Fault designer agent" / f"p2_fault_designer_{model_tag}.py",
        )
        sensor_mod = _load_module_from_path(
            f"p2_sensor_agent_{model_tag}",
            project_root / "src" / "Phase2" / "Sensor agent" / f"p2_sensor_agent_{model_tag}.py",
        )

        episodes = json.loads(input_episodes_path.read_text(encoding="utf-8"))

        print(f"\n=== Phase 2 Step 4: Validator Agent ({model_tag}) ===")
        validated_episodes, summary = validate_and_repair_dataset(
            episodes=episodes,
            fault_map=fault_map,
            designer_mod=designer_mod,
            sensor_mod=sensor_mod,
            max_retries=3,
            base_seed=500,
        )

        print(f"  Total Episodes Validated : {summary['total_episodes']}")
        print(f"  Passed First Try         : {summary['passed_first_try']}")
        print(f"  Regenerated & Passed     : {summary['regenerated_and_passed']}")
        print(f"  Total Rejected Attempts  : {summary['total_rejected_attempts']}")
        if summary["rejection_reasons_breakdown"]:
            print(f"  Rejection Reasons        : {summary['rejection_reasons_breakdown']}")
        else:
            print("  Rejection Reasons        : None (0 rejections)")

        validated_out_path = out_dir / f"validated_episodes_{model_tag}.json"
        report_out_path = out_dir / f"validation_report_{model_tag}.json"

        validated_out_path.write_text(json.dumps(validated_episodes, indent=2), encoding="utf-8")
        report_out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        print(f"Saved validated episodes -> {validated_out_path}")
        print(f"Saved validation report  -> {report_out_path}")


if __name__ == "__main__":
    main()