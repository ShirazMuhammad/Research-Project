import json
import time
from pathlib import Path
import ollama

# Select the frozen local Ollama reasoning model from models.md
MODEL = "qwen3:8b"

# Resolve the project root folder automatically so PyCharm saves logs in the right place
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Define 3 hand-made IIoT faults using the exact fault types listed in student_todo.pdf
HAND_MADE_FAULTS = [
    {
        "id": "fault_01",
        "alert": "Pump-01 triggered a high-temperature alarm on Line A.",
        "sensors": {
            "Pump-01": {
                "temperature": "92.5 C (normal: 45-65 C)",
                "flow_rate": "18 L/min (normal: 50 L/min)",
            }
        },
        "ground_truth": {
            "root_cause": "overheating_pump",
            "action": "inspect_coolant_and_clear_blockage",
        },
    },
    {
        "id": "fault_02",
        "alert": "Motor-03 is making abnormal mechanical noise on Conveyor 2.",
        "sensors": {
            "Motor-03": {
                "vibration": "9.8 mm/s (normal: <2.5 mm/s)",
                "temperature": "68.0 C (normal: 45-65 C)",
            }
        },
        "ground_truth": {
            "root_cause": "bearing_wear",
            "action": "replace_motor_bearings_and_realign",
        },
    },
    {
        "id": "fault_03",
        "alert": "Gateway-02 is reporting high packet delay on Zone B.",
        "sensors": {
            "Gateway-02": {
                "packet_loss": "24% (normal: <1%)",
                "latency": "480 ms (normal: <20 ms)",
            }
        },
        "ground_truth": {
            "root_cause": "network_congestion",
            "action": "throttle_polling_rate_and_check_switch",
        },
    },
]

# Hold the active fault data and final submitted diagnosis during one episode
CURRENT_FAULT = {}
SUBMITTED = {}


# Tool 1: Read a live sensor value for a given industrial device and metric
def read_sensor(device: str, metric: str) -> str:
    """Read a live sensor measurement (such as temperature, flow_rate, vibration, packet_loss, or latency) from a device."""
    sensors = CURRENT_FAULT.get("sensors", {})
    # Return valid device names if the agent queries an unknown device ID
    if device not in sensors:
        return f"Device '{device}' not found. Available devices: {list(sensors.keys())}"
    device_data = sensors[device]
    # Return valid metric names if the agent queries an unsupported metric
    if metric not in device_data:
        return f"Metric '{metric}' unavailable for {device}. Available metrics: {list(device_data.keys())}"
    return f"{device} {metric} = {device_data[metric]}"


# Tool 2: Record the final diagnosis and finish the troubleshooting episode
def submit_diagnosis(device: str, root_cause: str, action: str) -> str:
    """Submit the final root cause and recommended corrective action to end the episode."""
    SUBMITTED["device"] = device
    SUBMITTED["root_cause"] = root_cause
    SUBMITTED["action"] = action
    return f"Diagnosis recorded for {device}: root_cause='{root_cause}', action='{action}'."


# Instruct the LLM to follow a clean ReAct (Think -> Act -> Observe) troubleshooting workflow
SYSTEM_PROMPT = (
    "You are an IIoT troubleshooting ReAct agent. "
    "First call read_sensor to check the measurements of the device mentioned in the alert. "
    "Once you identify the fault, call submit_diagnosis with the device name, a short snake_case root_cause, and a clear corrective action."
)


# Execute one full ReAct troubleshooting loop on a single hand-made fault
def run_episode(fault: dict, max_steps: int = 6) -> dict:
    global CURRENT_FAULT, SUBMITTED
    # Reset episode state before starting the new fault
    CURRENT_FAULT = fault
    SUBMITTED = {}

    # Initialize the conversation with the system instructions and incoming plant alert
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Incident Alert: {fault['alert']}"},
    ]
    trace = []
    start_time = time.time()

    print(f"\n==================== {fault['id'].upper()} ====================")
    print(f"Alert: {fault['alert']}")

    # Repeat the Think -> Call Tool -> Observe cycle until a diagnosis is submitted or max_steps is reached
    for step in range(1, max_steps + 1):
        # Send the conversation history and the 2 available tools to Ollama with deterministic decoding
        response = ollama.chat(
            model=MODEL,
            messages=messages,
            tools=[read_sensor, submit_diagnosis],
            options={"temperature": 0},
        )
        msg = response.message
        messages.append(msg)

        # Stop early if the model finishes speaking without requesting any tool call
        if not msg.tool_calls:
            trace.append({"step": step, "thought": msg.content, "tool": None})
            break

        # Execute each tool requested by the model and feed the observation back into the chat
        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = tc.function.arguments
            print(f"[Step {step}] Action : {fn_name}({fn_args})")

            # Route the tool call to the matching Python function
            if fn_name == "read_sensor":
                obs = read_sensor(**fn_args)
            elif fn_name == "submit_diagnosis":
                obs = submit_diagnosis(**fn_args)
            else:
                obs = f"Unknown tool: {fn_name}"

            print(f"[Step {step}] Observe: {obs}")
            trace.append({"step": step, "tool": fn_name, "args": fn_args, "observation": obs})
            messages.append({"role": "tool", "content": obs})

        # Exit the loop immediately once submit_diagnosis has been called
        if SUBMITTED:
            break

    # Calculate total episode duration and print a clear comparison against ground truth
    elapsed = round(time.time() - start_time, 2)
    print(f"Result ({elapsed}s) -> Submitted: {SUBMITTED} | Expected: {fault['ground_truth']}")

    return {
        "fault_id": fault["id"],
        "model": MODEL,
        "alert": fault["alert"],
        "submitted": SUBMITTED,
        "ground_truth": fault["ground_truth"],
        "elapsed_sec": elapsed,
        "steps": trace,
    }


# Run all 3 Gate 1 faults and save the structured trace log to results/gate1_logs.json
if __name__ == "__main__":
    # Remove any accidental nested src/results folder if created earlier
    nested_results = Path(__file__).resolve().parent / "results"
    if nested_results.exists() and nested_results.is_dir():
        for item in nested_results.iterdir():
            item.unlink()
        nested_results.rmdir()

    # Ensure the top-level results directory exists and save the final Gate 1 log file
    results_dir = PROJECT_ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    all_logs = [run_episode(fault) for fault in HAND_MADE_FAULTS]
    output_path = results_dir / "gate1_logs.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_logs, f, indent=2)

    print(f"\nSaved Gate 1 logs to: {output_path}")