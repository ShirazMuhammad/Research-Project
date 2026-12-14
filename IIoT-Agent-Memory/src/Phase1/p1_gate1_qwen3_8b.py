import json
import time
from pathlib import Path
import ollama

# Target Ollama model
MODEL_NAME = "qwen3:8b"

# Three hand-made industrial fault scenarios for Gate 1 verification
HAND_MADE_FAULTS = {
    "Pump-01": {
        "alert": "High temperature warning on Pump-01",
        "sensor": {"temperature_c": 96.5, "flow_rate_lpm": 18.2},
        "alarm": "ALM-201: PUMP_OVERTEMP - Coolant return blocked",
        "expected_cause": "overheating_pump",
        "match_keywords": ["overheating", "overtemp", "coolant"],
    },
    "Motor-02": {
        "alert": "Abnormal vibration detected on Motor-02",
        "sensor": {"vibration_mm_s": 9.8, "temperature_c": 74.0},
        "alarm": "ALM-101: HIGH_VIBRATION - Bearing harmonic spike at 3.2 kHz",
        "expected_cause": "bearing_wear",
        "match_keywords": ["bearing", "vibration"],
    },
    "PLC-03": {
        "alert": "Process trip triggered on PLC-03",
        "sensor": {"pressure_bar": 6.0, "cpu_load_pct": 24.0},
        "alarm": "ALM-501: FALSE_HIGH_PRESSURE_TRIP - Config checksum altered",
        "expected_cause": "misconfigured_threshold",
        "match_keywords": ["misconfigured", "threshold", "checksum", "false"],
    },
}


# Tool 1: Return current sensor readings for a given device
def read_sensor(device: str) -> str:
    """Read live sensor values for a given device."""
    fault = HAND_MADE_FAULTS.get(device)
    if not fault:
        return json.dumps({"error": f"Unknown device: {device}"})
    return json.dumps({"device": device, "sensors": fault["sensor"]})


# Tool 2: Return active SCADA/PLC alarm text for a given device
def get_alarm_log(device: str) -> str:
    """Get the active alarm log entry for a given device."""
    fault = HAND_MADE_FAULTS.get(device)
    if not fault:
        return json.dumps({"error": f"Unknown device: {device}"})
    return json.dumps({"device": device, "alarm": fault["alarm"]})


TOOLS = [read_sensor, get_alarm_log]
TOOL_MAP = {
    "read_sensor": read_sensor,
    "get_alarm_log": get_alarm_log,
}


# Execute one ReAct troubleshooting loop: Think -> Call Tool -> Observe -> Repeat
def run_episode(device: str, fault_info: dict, max_steps: int = 5) -> dict:
    system_prompt = (
        "You are an IIoT industrial troubleshooting agent.\n"
        "You have two tools: read_sensor(device) and get_alarm_log(device).\n"
        "Call both tools first to gather evidence, then provide a concise final diagnosis "
        "stating the exact root cause and recommended corrective action."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Alert: {fault_info['alert']}. Diagnose {device}."},
    ]

    trace = []
    final_answer = ""
    start_time = time.time()

    for step in range(1, max_steps + 1):
        # Think and decide next tool call or final diagnosis (think=False keeps Qwen3 fast)
        response = ollama.chat(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            think=False,
            keep_alive="10m",
            options={
                "temperature": 0.0,
                "num_ctx": 2048,
            },
        )
        msg = response["message"]
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []

        # Execute requested tools and append observations to the conversation
        if tool_calls:
            for call in tool_calls:
                fn_name = call["function"]["name"]
                fn_args = call["function"].get("arguments", {})
                if isinstance(fn_args, str):
                    fn_args = json.loads(fn_args)

                tool_fn = TOOL_MAP.get(fn_name)
                observation = (
                    tool_fn(**fn_args)
                    if tool_fn
                    else json.dumps({"error": f"Unknown tool: {fn_name}"})
                )

                trace.append({
                    "step": step,
                    "thought": (msg.get("content") or "").strip(),
                    "tool": fn_name,
                    "args": fn_args,
                    "observation": json.loads(observation),
                })

                messages.append({
                    "role": "tool",
                    "content": observation,
                })
        else:
            # Model finished tool checks and produced its final diagnosis
            final_answer = (msg.get("content") or "").strip()
            trace.append({
                "step": step,
                "final_response": final_answer,
            })
            break

    elapsed = round(time.time() - start_time, 2)
    answer_lower = final_answer.lower()
    expected = fault_info["expected_cause"]

    # Check if the final diagnosis matches the expected root cause
    solved = (
        expected in answer_lower
        or expected.replace("_", " ") in answer_lower
        or any(kw in answer_lower for kw in fault_info["match_keywords"])
    )

    return {
        "model": MODEL_NAME,
        "device": device,
        "alert": fault_info["alert"],
        "expected_cause": expected,
        "final_answer": final_answer,
        "solved": solved,
        "steps": len(trace),
        "latency_sec": elapsed,
        "trace": trace,
    }


def main():
    project_root = Path(__file__).resolve().parents[2]
    output_dir = project_root / "results" / "Phase1"
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== Gate 1 ReAct Test: {MODEL_NAME} ===")
    results = []

    for device, fault_info in HAND_MADE_FAULTS.items():
        episode_result = run_episode(device, fault_info)
        results.append(episode_result)
        print(
            f"  [{device}] Solved: {episode_result['solved']} | "
            f"Steps: {episode_result['steps']} | Time: {episode_result['latency_sec']}s"
        )

    output_file = output_dir / "gate1_qwen3_8b.json"
    output_file.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved -> {output_file}")


if __name__ == "__main__":
    main()