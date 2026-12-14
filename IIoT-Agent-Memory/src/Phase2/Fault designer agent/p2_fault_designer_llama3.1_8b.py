import json
import random
from pathlib import Path
import ollama

# Use llama3.1:8b (fastest 100%-accurate model from Gate 1)
DESIGNER_MODEL = "llama3.1:8b"


def load_fault_configs(config_path: Path) -> list[dict]:
    """Load the 12 fault definitions from config/faults.json."""
    data = json.loads(config_path.read_text(encoding="utf-8"))
    return data["faults"]


def _sample_fallback_values(fault_spec: dict, rng: random.Random) -> dict[str, float]:
    """Generate valid numeric fault values inside fault_ranges if LLM output needs clamping."""
    values = {}
    for metric, bounds in fault_spec["fault_ranges"].items():
        low, high = float(bounds[0]), float(bounds[1])
        values[metric] = round(rng.uniform(low, high), 2)
    return values


def design_fault_scenario(
    fault_spec: dict,
    occurrence_idx: int,
    seed: int = 42,
) -> dict:
    """
    Fault Designer Agent (Phase 2 - Step 2):
    Proposes a fault scenario (device name, target values, how the fault develops)
    and saves the immutable ground truth (root_cause + correct_action).
    """
    rng = random.Random(seed + occurrence_idx)
    prefix = fault_spec["asset_prefix"]
    line_tag = rng.choice(["A", "B", "C", "D"])
    device_name = f"{prefix}-{line_tag}{occurrence_idx:02d}"

    # Build strict numeric bounds hint for the LLM designer
    ranges_text = ", ".join(
        f"{metric}: [{bounds[0]}, {bounds[1]}] {fault_spec['units'].get(metric, '')}"
        for metric, bounds in fault_spec["fault_ranges"].items()
    )

    prompt = (
        f"You are an IIoT Fault Designer Agent for an industrial plant.\n"
        f"Design one realistic fault scenario for:\n"
        f"- Fault Type: {fault_spec['root_cause']}\n"
        f"- Category: {fault_spec['category']}\n"
        f"- Assigned Device Name: {device_name}\n"
        f"- Required Fault Value Ranges: {ranges_text}\n\n"
        f"Return ONLY a JSON object with these exact keys:\n"
        f"1. \"device\": \"{device_name}\"\n"
        f"2. \"target_values\": object mapping each metric to a realistic float inside the required fault range\n"
        f"3. \"progression_type\": either \"gradual_drift\" or \"sudden_step\"\n"
        f"4. \"how_it_develops\": 1-2 short technical sentences explaining how the fault develops on {device_name}"
    )

    fallback_values = _sample_fallback_values(fault_spec, rng)

    try:
        response = ollama.chat(
            model=DESIGNER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            format="json",
            keep_alive="10m",
            options={
                "temperature": 0.4,
                "num_ctx": 1024,
            },
        )
        raw_content = response["message"]["content"].strip()
        proposal = json.loads(raw_content)
    except Exception:
        proposal = {}

    # Validate and clamp proposed target values so every value strictly matches fault_ranges
    clean_values = {}
    proposed_vals = proposal.get("target_values", {}) if isinstance(proposal, dict) else {}
    for metric, bounds in fault_spec["fault_ranges"].items():
        low, high = float(bounds[0]), float(bounds[1])
        val = proposed_vals.get(metric)
        if isinstance(val, (int, float)) and low <= float(val) <= high:
            clean_values[metric] = round(float(val), 2)
        else:
            clean_values[metric] = fallback_values[metric]

    progression = proposal.get("progression_type", "gradual_drift")
    if progression not in ("gradual_drift", "sudden_step"):
        progression = "gradual_drift"

    how_it_develops = str(proposal.get("how_it_develops", "")).strip()
    if not how_it_develops:
        how_it_develops = (
            f"{fault_spec['root_cause']} develops via {progression.replace('_', ' ')} on {device_name}, "
            f"pushing telemetry into abnormal operating thresholds."
        )

    # Return the complete scenario together with immutable ground truth
    return {
        "scenario_id": f"{fault_spec['root_cause']}_occ{occurrence_idx:02d}",
        "device": device_name,
        "fault_type": fault_spec["root_cause"],
        "category": fault_spec["category"],
        "target_values": clean_values,
        "progression_type": progression,
        "how_it_develops": how_it_develops,
        "ground_truth": {
            "device": device_name,
            "root_cause": fault_spec["root_cause"],
            "correct_action": fault_spec["correct_action"],
        },
    }


def main():
    project_root = Path(__file__).resolve().parents[3]
    config_path = project_root / "config" / "faults.json"
    output_dir = project_root / "data" / "Fault Agent"
    output_dir.mkdir(parents=True, exist_ok=True)

    faults = load_fault_configs(config_path)
    print(f"=== Phase 2 Step 2: Fault Designer Agent ({DESIGNER_MODEL}) ===")

    # Generate 1 preview scenario per fault type (12 total) to verify Step 2
    designed_scenarios = []
    for idx, fault_spec in enumerate(faults, start=1):
        scenario = design_fault_scenario(fault_spec, occurrence_idx=1, seed=100 + idx)
        designed_scenarios.append(scenario)
        print(
            f"  [{idx:02d}/12] {scenario['device']} | Fault: {scenario['fault_type']} | "
            f"Values: {scenario['target_values']} | Mode: {scenario['progression_type']}"
        )

    out_file = output_dir / "designed_scenarios_llama3.1_8b.json"
    out_file.write_text(json.dumps(designed_scenarios, indent=2), encoding="utf-8")
    print(f"Saved preview scenarios & ground truth -> {out_file}")


if __name__ == "__main__":
    main()