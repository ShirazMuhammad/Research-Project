import importlib.util
import json
from pathlib import Path


def _load_module_from_path(module_name: str, file_path: Path):
    """Dynamically load a Python module from a path (handles folder names with spaces)."""
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    # Resolves from src/Phase2/Frozen Dataset/ -> IIoT-Agent-Memory/
    project_root = Path(__file__).resolve().parents[3]
    config_path = project_root / "config" / "faults.json"
    out_dir = project_root / "data" / "Frozen Dataset"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Load verified Step 2 (Fault Designer), Step 3 (Sensor Agent), and Step 4 (Validator)
    designer_mod = _load_module_from_path(
        "p2_fault_designer",
        project_root / "src" / "Phase2" / "Fault designer agent" / "p2_fault_designer_llama3.1_8b.py",
    )
    sensor_mod = _load_module_from_path(
        "p2_sensor_agent",
        project_root / "src" / "Phase2" / "Sensor agent" / "p2_sensor_agent_llama3.1_8b.py",
    )
    validator_mod = _load_module_from_path(
        "p2_validator",
        project_root / "src" / "Phase2" / "Validator Agent" / "p2_validator.py",
    )

    faults = designer_mod.load_fault_configs(config_path)
    fault_map = {f["root_cause"]: f for f in faults}

    occurrences_per_fault = 5
    total_target = len(faults) * occurrences_per_fault

    print(f"=== Phase 2 Step 5: Generating {total_target} Base Episodes (12 Faults x 5 Occurrences) ===")

    raw_episodes = []
    seen_devices_per_fault: dict[str, set[str]] = {f["root_cause"]: set() for f in faults}
    sectors = ["A", "B", "C", "D", "E"]

    for f_idx, fault_spec in enumerate(faults, start=1):
        root_cause = fault_spec["root_cause"]
        print(f"\n[{f_idx:02d}/12] Fault Type: {root_cause}")

        for occ in range(1, occurrences_per_fault + 1):
            base_seed = 1000 + f_idx * 100 + occ * 17
            scenario = designer_mod.design_fault_scenario(
                fault_spec=fault_spec,
                occurrence_idx=occ,
                seed=base_seed,
            )

            # Guarantee distinct device names across all 5 occurrences of each fault
            if scenario["device"] in seen_devices_per_fault[root_cause]:
                unique_dev = f"{fault_spec['asset_prefix']}-{sectors[(occ - 1) % len(sectors)]}{occ:02d}"
                scenario["device"] = unique_dev
                scenario["ground_truth"]["device"] = unique_dev
            seen_devices_per_fault[root_cause].add(scenario["device"])

            episode = sensor_mod.generate_episode_from_scenario(
                scenario=scenario,
                fault_spec=fault_spec,
                seed=base_seed + 7,
            )
            raw_episodes.append(episode)
            print(
                f"  - Occ {occ}/5 | ID: {episode['episode_id']} | Device: {episode['device']} | "
                f"End Values: {{k: v[-1] for k, v in episode['sensors'].items()}}"
            )

    print("\n=== Running Step 4 Validator on All 60 Episodes ===")
    validated_episodes, validation_summary = validator_mod.validate_and_repair_dataset(
        episodes=raw_episodes,
        fault_map=fault_map,
        designer_mod=designer_mod,
        sensor_mod=sensor_mod,
        max_retries=3,
        base_seed=9000,
    )

    print(f"  Total Validated Episodes : {validation_summary['total_episodes']}")
    print(f"  Passed First Try         : {validation_summary['passed_first_try']}")
    print(f"  Regenerated & Passed     : {validation_summary['regenerated_and_passed']}")
    print(f"  Total Rejected Attempts  : {validation_summary['total_rejected_attempts']}")
    print(f"  Rejection Breakdown      : {validation_summary['rejection_reasons_breakdown']}")

    base_file = out_dir / "episodes_60_base.json"
    report_file = out_dir / "frozen_dataset_validation_report.json"

    base_file.write_text(json.dumps(validated_episodes, indent=2), encoding="utf-8")
    report_file.write_text(json.dumps(validation_summary, indent=2), encoding="utf-8")

    print(f"Saved Base 60 Episodes  -> {base_file}")
    print(f"Saved Validation Report -> {report_file}")


if __name__ == "__main__":
    main()