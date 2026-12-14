import json
import random
from pathlib import Path
import ollama

# Target Ollama model for Step 3 Sensor Agent
SENSOR_AGENT_MODEL = "llama3.1:8b"

# Physical metrics that cannot be negative
NON_NEGATIVE_METRICS = {
    "flow_rate_lpm",
    "packet_loss_pct",
    "memory_usage_pct",
    "coolant_level_pct",
    "signal_noise_mv",
    "vibration_mm_s",
    "pressure_bar",
    "suction_pressure_bar",
    "differential_pressure_bar",
    "bus_voltage_v",
    "current_draw_a",
    "actuator_current_ma",
    "scan_cycle_ms",
    "cpu_load_pct",
}


def _clamp_physical_bounds(metric: str, value: float) -> float:
    """Enforce realistic lower physical bounds on noisy sensor values."""
    if metric == "latency_ms":
        return max(1.0, value)
    if metric in NON_NEGATIVE_METRICS:
        return max(0.0, value)
    return value


def _generate_time_series(
    fault_spec: dict,
    target_values: dict[str, float],
    progression_type: str,
    rng: random.Random,
    num_points: int = 8,
) -> dict[str, list[float]]:
    """Generate an 8-point numeric sensor time series from normal baseline into fault state."""
    series = {}
    for metric, target_val in target_values.items():
        norm_low, norm_high = fault_spec["normal_ranges"][metric]
        baseline = rng.uniform(float(norm_low), float(norm_high))
        target = float(target_val)
        span = abs(target - baseline)
        noise_scale = max(span * 0.03, 0.05)

        points = []
        for idx in range(num_points):
            ratio = idx / (num_points - 1)
            if progression_type == "sudden_step":
                base_val = baseline if idx < (num_points // 2) else target
            else:
                base_val = baseline + (target - baseline) * ratio

            noisy_val = base_val + rng.uniform(-noise_scale, noise_scale)
            if idx == num_points - 1:
                noisy_val = target

            noisy_val = _clamp_physical_bounds(metric, noisy_val)
            points.append(round(noisy_val, 2))

        series[metric] = points
    return series


def _generate_operator_note(
    scenario: dict,
    fault_spec: dict,
    sensor_readings: dict[str, list[float]],
) -> str:
    """Use llama3.1:8b to write a realistic shift operator field note without leaking root_cause."""
    latest_readings = {m: vals[-1] for m, vals in sensor_readings.items()}
    prompt = (
        f"You are an industrial IIoT shift operator logging a quick field note.\n"
        f"Device: {scenario['device']} (Category: {fault_spec['category']})\n"
        f"Active Alarms: {', '.join(fault_spec['alarm_codes'])}\n"
        f"Latest Telemetry: {json.dumps(latest_readings)}\n"
        f"Hidden Context: {scenario['how_it_develops']}\n\n"
        f"Write ONE short, realistic operator note (1-2 sentences, max 35 words) describing "
        f"observed symptoms without naming the exact root cause label '{fault_spec['root_cause']}'. "
        f"Return plain text only."
    )

    try:
        response = ollama.chat(
            model=SENSOR_AGENT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            keep_alive="10m",
            options={"temperature": 0.3, "num_ctx": 1024},
        )
        note = response["message"]["content"].strip().strip('"')
        if note:
            return note
    except Exception:
        pass

    return (
        f"Operator check on {scenario['device']}: abnormal telemetry observed "
        f"({latest_readings}) alongside active alarm {fault_spec['alarm_codes'][0]}."
    )


def generate_episode_from_scenario(
    scenario: dict,
    fault_spec: dict,
    seed: int = 42,
) -> dict:
    """Convert a hidden scenario into numeric sensor readings, alarm logs, and operator notes."""
    rng = random.Random(seed)
    device = scenario["device"]

    sensor_readings = _generate_time_series(
        fault_spec=fault_spec,
        target_values=scenario["target_values"],
        progression_type=scenario["progression_type"],
        rng=rng,
        num_points=8,
    )

    timestamps = ["08:00", "08:05", "08:10", "08:15", "08:20", "08:25", "08:30", "08:35"]
    alarm_logs = []
    for idx, code in enumerate(fault_spec["alarm_codes"]):
        ts = timestamps[min(4 + idx * 2, len(timestamps) - 1)]
        alarm_logs.append({
            "timestamp": ts,
            "device": device,
            "code": code,
            "severity": "CRITICAL" if idx == 0 else "WARNING",
        })

    operator_note = _generate_operator_note(scenario, fault_spec, sensor_readings)

    return {
        "episode_id": scenario["scenario_id"],
        "device": device,
        "category": fault_spec["category"],
        "alert": f"{fault_spec['alarm_codes'][0]} reported on {device}",
        "timestamps": timestamps,
        "sensors": sensor_readings,
        "units": fault_spec["units"],
        "alarm_logs": alarm_logs,
        "operator_notes": operator_note,
        "diagnostic_probe": {
            "test_name": fault_spec["diagnostic_test"],
            "result": fault_spec["diagnostic_output"],
        },
        "ground_truth": scenario["ground_truth"],
    }


def main():
    project_root = Path(__file__).resolve().parents[3]
    config_path = project_root / "config" / "faults.json"
    scenarios_path = project_root / "data" / "Fault Agent" / "designed_scenarios_llama3.1_8b.json"
    output_path = project_root / "data" / "Sensor Agent" / "sensor_episodes_llama3.1_8b.json"

    fault_map = {
        f["root_cause"]: f
        for f in json.loads(config_path.read_text(encoding="utf-8"))["faults"]
    }
    scenarios = json.loads(scenarios_path.read_text(encoding="utf-8"))

    print(f"=== Phase 2 Step 3: Sensor Agent ({SENSOR_AGENT_MODEL}) ===")
    episodes = []
    for idx, scenario in enumerate(scenarios, start=1):
        fault_spec = fault_map[scenario["fault_type"]]
        ep = generate_episode_from_scenario(scenario, fault_spec, seed=200 + idx)
        episodes.append(ep)
        print(f"  [{idx:02d}/12] {ep['episode_id']} -> Alarms: {len(ep['alarm_logs'])} | Note: {ep['operator_notes'][:65]}...")

    output_path.write_text(json.dumps(episodes, indent=2), encoding="utf-8")
    print(f"Saved sensor episodes -> {output_path}")


if __name__ == "__main__":
    main()