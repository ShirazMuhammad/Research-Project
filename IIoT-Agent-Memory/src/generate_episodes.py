import json
import random
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. Project Paths
# ---------------------------------------------------------------------------
# Locate the main IIoT-Agent-Memory root directory automatically so the script
# always finds config/faults.json and writes outputs into data/ regardless of
# which working directory PyCharm uses.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FAULTS_CONFIG_PATH = PROJECT_ROOT / "config" / "faults.json"
DATA_DIR = PROJECT_ROOT / "data"

# ---------------------------------------------------------------------------
# 2. Plant Equipment & Alert Templates
# ---------------------------------------------------------------------------
# Available physical devices on the factory floor grouped by asset prefix.
# Every generated episode picks one specific device ID from the matching group.
DEVICE_POOL = {
    "Motor": [f"Motor-0{i}" for i in range(1, 7)],
    "Pump": [f"Pump-0{i}" for i in range(1, 7)],
    "TempSensor": [f"TempSensor-0{i}" for i in range(1, 9)],
    "Gateway": [f"Gateway-0{i}" for i in range(1, 5)],
    "PLC": [f"PLC-0{i}" for i in range(1, 5)],
    "FilterUnit": [f"FilterUnit-0{i}" for i in range(1, 5)],
    "Valve": [f"Valve-0{i}" for i in range(1, 7)],
    "PowerNode": [f"PowerNode-0{i}" for i in range(1, 5)],
    "Chiller": [f"Chiller-0{i}" for i in range(1, 4)],
    "SensorNode": [f"SensorNode-0{i}" for i in range(1, 7)],
}

# Initial SCADA alert messages shown to the agent at the start of an episode.
# Notice these describe the symptom without giving away the exact root cause.
ALERT_TEMPLATES = {
    "bearing_wear": "{device} reported abnormal mechanical vibration and acoustic noise on Line A.",
    "overheating_pump": "{device} triggered a high-temperature and reduced-flow warning on Loop 2.",
    "sensor_drift": "{device} is reporting an unusually high temperature reading compared to the zone.",
    "network_congestion": "{device} is experiencing heavy telemetry packet drops and response delay.",
    "misconfigured_threshold": "{device} triggered a false high-pressure trip despite stable line operation.",
    "pump_cavitation": "{device} is vibrating heavily with unstable inlet suction pressure.",
    "clogged_filter": "{device} triggered a high differential pressure alarm across the primary strainer.",
    "valve_stuck_closed": "{device} reports zero downstream flow while commanded open.",
    "power_supply_sag": "{device} logged a 24V DC bus undervoltage warning under load.",
    "plc_memory_leak": "{device} triggered a critical RAM utilization and scan-cycle overrun alarm.",
    "coolant_leak": "{device} reported a low reservoir level and rising discharge temperature.",
    "loose_wiring_terminal": "{device} is showing intermittent signal noise and framing errors on the field bus.",
}


# ---------------------------------------------------------------------------
# 3. Helper Functions
# ---------------------------------------------------------------------------
def sample_metric_value(low: float, high: float, rng: random.Random) -> float:
    """
    Pick a realistic sensor reading inside [low, high], rounded to two decimal places.
    Using the passed random generator keeps every generated value reproducible.
    """
    return round(rng.uniform(low, high), 2)


def build_episode(episode_id: str, fault_spec: dict, rng: random.Random) -> dict:
    """
    Construct one complete fault episode dictionary from a fault specification.
    Includes the initial alert, simulated live sensor metrics, SCADA alarm codes,
    expected diagnostic test output, and hidden ground-truth labels for scoring.
    """
    root_cause = fault_spec["root_cause"]
    prefix = fault_spec["asset_prefix"]

    # Pick a specific piece of plant equipment (e.g., Motor-03) for this incident
    device = rng.choice(DEVICE_POOL[prefix])

    # Generate abnormal sensor measurements within the fault's expected range
    sensors = {}
    for metric_name, bounds in fault_spec["fault_ranges"].items():
        sensors[metric_name] = {
            "value": sample_metric_value(bounds[0], bounds[1], rng),
            "unit": fault_spec["units"][metric_name],
            "normal_range": fault_spec["normal_ranges"][metric_name],
        }

    # Format the active alarm codes as timestamped SCADA log entries
    alarms = [
        {"timestamp": "2026-12-09T08:14:00Z", "device": device, "code": code}
        for code in fault_spec["alarm_codes"]
    ]

    return {
        "episode_id": episode_id,
        "device": device,
        "asset_prefix": prefix,
        "category": fault_spec["category"],
        "alert": ALERT_TEMPLATES[root_cause].format(device=device),
        "sensors": {device: sensors},
        "alarms": alarms,
        "diagnostic": {
            "test_name": fault_spec["diagnostic_test"],
            "result": fault_spec["diagnostic_output"],
        },
        "ground_truth": {
            "root_cause": root_cause,
            "correct_action": fault_spec["correct_action"],
        },
    }


def validate_episodes(episodes: list, fault_map: dict) -> None:
    """
    Verify that every generated episode is complete, uses unique IDs, matches
    the canonical ground-truth labels, and keeps sensor values inside valid bounds.
    Raises an AssertionError immediately if any record is malformed.
    """
    assert len(episodes) > 0, "Episode list is empty."
    seen_ids = set()

    for ep in episodes:
        ep_id = ep["episode_id"]
        assert ep_id not in seen_ids, f"Duplicate episode_id found: {ep_id}"
        seen_ids.add(ep_id)

        # Confirm the ground-truth root cause and corrective action match faults.json
        gt = ep["ground_truth"]
        rc = gt["root_cause"]
        assert rc in fault_map, f"Unknown root_cause '{rc}' in {ep_id}"

        spec = fault_map[rc]
        assert gt["correct_action"] == spec["correct_action"], f"Action mismatch in {ep_id}"
        assert ep["device"].startswith(spec["asset_prefix"]), f"Wrong device prefix in {ep_id}"
        assert len(ep["alarms"]) >= 1, f"Missing alarms in {ep_id}"

        # Confirm every generated sensor value lies inside its defined fault range
        device_sensors = ep["sensors"][ep["device"]]
        for metric, (low, high) in spec["fault_ranges"].items():
            val = device_sensors[metric]["value"]
            assert low <= val <= high, f"Out-of-range {metric}={val} in {ep_id} (expected {low}..{high})"


# ---------------------------------------------------------------------------
# 4. Main Generation & Validation Pipeline
# ---------------------------------------------------------------------------
def main() -> None:
    """
    Load config/faults.json, generate 24 training episodes (2 per fault) and
    60 evaluation episodes (5 per fault) with a fixed seed, validate all records,
    and write both datasets to data/train_episodes.json and data/test_episodes.json.
    """
    # Fixed seed ensures the exact same dataset is generated on every run
    rng = random.Random(42)

    with open(FAULTS_CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    fault_list = config["faults"]
    fault_map = {item["root_cause"]: item for item in fault_list}

    train_episodes = []
    test_episodes = []
    train_idx = 1
    test_idx = 1

    # Generate balanced episodes across all 12 fault categories
    for spec in fault_list:
        for _ in range(2):
            train_episodes.append(build_episode(f"train_{train_idx:03d}", spec, rng))
            train_idx += 1

        for _ in range(5):
            test_episodes.append(build_episode(f"test_{test_idx:03d}", spec, rng))
            test_idx += 1

    # Shuffle episodes so sequential memory tests encounter mixed fault types
    rng.shuffle(train_episodes)
    rng.shuffle(test_episodes)

    # Validate every episode before saving to disk
    validate_episodes(train_episodes, fault_map)
    validate_episodes(test_episodes, fault_map)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    train_path = DATA_DIR / "train_episodes.json"
    test_path = DATA_DIR / "test_episodes.json"

    with open(train_path, "w", encoding="utf-8") as f:
        json.dump(train_episodes, f, indent=2)

    with open(test_path, "w", encoding="utf-8") as f:
        json.dump(test_episodes, f, indent=2)

    print(f"PASS -> Validated and saved {len(train_episodes)} train episodes to: {train_path}")
    print(f"PASS -> Validated and saved {len(test_episodes)} test episodes to:  {test_path}")


if __name__ == "__main__":
    main()