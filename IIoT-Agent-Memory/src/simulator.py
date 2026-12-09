import json
import time
from pathlib import Path
import ollama

# ---------------------------------------------------------------------------
# 1. Project Paths & Model Configuration
# ---------------------------------------------------------------------------
# Anchor all file paths to the main IIoT-Agent-Memory root directory so the
# script always finds docs/, data/, and results/ cleanly regardless of where
# PyCharm launches it.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANUAL_PATH = PROJECT_ROOT / "docs" / "maintenance_manual.md"
TEST_DATA_PATH = PROJECT_ROOT / "data" / "test_episodes.json"
RESULTS_DIR = PROJECT_ROOT / "results"

# Primary reasoning model from models.md used for Gate 2 verification
MODEL = "qwen3:8b"

# Global variables holding the current fault episode being simulated and the
# final diagnosis dictionary submitted by the agent.
ACTIVE_EPISODE = {}
SUBMITTED_DIAGNOSIS = {}


# ---------------------------------------------------------------------------
# 2. Maintenance Manual Loader
# ---------------------------------------------------------------------------
def load_manual_sections() -> list:
    """
    Read docs/maintenance_manual.md from disk and split it into separate blocks
    at each '### ' heading. Splitting by section lets search_manual return only
    the relevant fault rules instead of dumping the entire manual into context.
    """
    # Load the full Markdown manual as a single UTF-8 string
    text = MANUAL_PATH.read_text(encoding="utf-8")

    # Split at every subsection heading ('### ') so each of the 12 faults is isolated
    raw_sections = text.split("\n### ")
    sections = []
    for idx, block in enumerate(raw_sections):
        if idx == 0:
            # Keep the top overview and disambiguation guide intact
            sections.append(block.strip())
        else:
            # Re-attach the '### ' prefix removed during splitting
            sections.append("### " + block.strip())
    return sections


# Preload the manual sections once at startup so search_manual responds instantly
MANUAL_SECTIONS = load_manual_sections()


# ---------------------------------------------------------------------------
# 3. The Five Plant Simulator Tools
# ---------------------------------------------------------------------------
def read_sensor(device: str, metric: str) -> str:
    """
    Tool 1: Read a live sensor measurement from the alerted plant device
    (for example: temperature_c, vibration_mm_s, flow_rate_lpm, or latency_ms).
    Returns a helpful hint if the agent asks for a wrong device or metric name.
    """
    # Check that the requested device exists in the current incident's telemetry
    sensors = ACTIVE_EPISODE.get("sensors", {})
    if device not in sensors:
        return f"Device '{device}' not found. Active device in alert: {list(sensors.keys())}"

    # Check that the requested metric exists on that specific device
    device_metrics = sensors[device]
    if metric not in device_metrics:
        return (
            f"Metric '{metric}' is not available on {device}. "
            f"Available metrics: {list(device_metrics.keys())}"
        )

    # Format the live numeric value alongside its normal operating bounds
    reading = device_metrics[metric]
    low, high = reading["normal_range"]
    return (
        f"{device} {metric} = {reading['value']} {reading['unit']} "
        f"(normal range: {low}–{high} {reading['unit']})"
    )


def get_alarm_log(device: str) -> str:
    """
    Tool 2: Retrieve all active timestamped SCADA/PLC alarm codes for a device.
    Gives the agent exact alarm identifiers (such as ALM-101) to look up in the manual.
    """
    # Verify the agent is querying the device involved in the active alert
    if device != ACTIVE_EPISODE.get("device"):
        return f"No active alarms found for '{device}'. Check device '{ACTIVE_EPISODE.get('device')}'."

    alarms = ACTIVE_EPISODE.get("alarms", [])
    if not alarms:
        return f"No active alarms logged for {device}."

    # Format each alarm record as a clean single-line log entry
    formatted = [f"[{a['timestamp']}] {a['device']} -> {a['code']}" for a in alarms]
    return "\n".join(formatted)


def search_manual(query: str) -> str:
    """
    Tool 3: Search the Plant-A Maintenance Manual by alarm code (e.g. 'ALM-101'),
    symptom keyword (e.g. 'vibration', 'packet_loss'), or asset type (e.g. 'Motor').
    Returns the top 2 matching sections so the agent gets exact canonical labels.
    """
    # Break the search query into lowercase keywords
    keywords = [word.strip().lower() for word in query.replace(",", " ").split() if word.strip()]
    if not keywords:
        return "Please provide a search keyword, alarm code, or device type."

    # Count how many query keywords appear in each manual section
    scored = []
    for section in MANUAL_SECTIONS:
        lower_sec = section.lower()
        hits = sum(1 for kw in keywords if kw in lower_sec)
        if hits > 0:
            scored.append((hits, section))

    if not scored:
        return f"No manual entries matched '{query}'. Try searching by alarm code (e.g., ALM-101) or asset type."

    # Sort sections from highest keyword overlap to lowest and return the top 2
    scored.sort(key=lambda item: item[0], reverse=True)
    top_matches = [sec for _, sec in scored[:2]]
    return "\n\n---\n\n".join(top_matches)


def run_diagnostic(device: str, test_name: str) -> str:
    """
    Tool 4: Run a targeted hardware or software diagnostic test on a device
    (for example: 'vibration_spectrum' or 'network_ping_and_buffer') to confirm
    the physical root cause before submitting the final answer.
    """
    # Ensure the agent runs the diagnostic on the active faulted device
    if device != ACTIVE_EPISODE.get("device"):
        return f"Cannot run diagnostic on '{device}'. Target device is '{ACTIVE_EPISODE.get('device')}'."

    diag = ACTIVE_EPISODE.get("diagnostic", {})
    expected_test = diag.get("test_name", "")

    # Guide the agent back to the manual if it guesses an unsupported test name
    if test_name.strip() != expected_test:
        return (
            f"Test '{test_name}' completed on {device}: no conclusive anomaly on that channel. "
            f"Check the maintenance manual for the recommended diagnostic test name."
        )

    # Return the simulated physical inspection finding
    return f"Diagnostic '{test_name}' on {device} RESULT: {diag.get('result')}"


def submit_diagnosis(device: str, root_cause: str, action: str) -> str:
    """
    Tool 5: Record the agent's final canonical root_cause and correct_action.
    Calling this tool populates SUBMITTED_DIAGNOSIS and signals the ReAct loop
    to end the current troubleshooting episode.
    """
    # Save clean, whitespace-trimmed values for exact-match evaluation
    SUBMITTED_DIAGNOSIS["device"] = device.strip()
    SUBMITTED_DIAGNOSIS["root_cause"] = root_cause.strip()
    SUBMITTED_DIAGNOSIS["action"] = action.strip()
    return (
        f"Diagnosis recorded for {device}: "
        f"root_cause='{SUBMITTED_DIAGNOSIS['root_cause']}', "
        f"action='{SUBMITTED_DIAGNOSIS['action']}'."
    )


# Register all 5 functions in a list passed directly to Ollama's tool-calling API
ALL_TOOLS = [read_sensor, get_alarm_log, search_manual, run_diagnostic, submit_diagnosis]


# ---------------------------------------------------------------------------
# 4. ReAct Troubleshooting Loop & Exact-Match Scorer
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "You are an Industrial IoT (IIoT) troubleshooting ReAct agent for Plant-A.\n"
    "Follow this strict 4-step workflow on every incident:\n"
    "1. Call get_alarm_log and read_sensor to inspect the alerted device's alarms and live metrics.\n"
    "2. Call search_manual using the alarm code or device type to find the exact canonical fault specification.\n"
    "3. Call run_diagnostic using the exact test name specified in the manual to confirm the fault.\n"
    "4. Call submit_diagnosis using the EXACT snake_case root_cause and correct_action from the manual."
)


def run_simulator_episode(episode: dict, max_steps: int = 8) -> dict:
    """
    Execute one complete troubleshooting episode using the 5 simulator tools.
    Resets episode state, runs the iterative Thought -> Action -> Observation
    loop up to max_steps, logs every tool call, and checks exact-match accuracy.
    """
    global ACTIVE_EPISODE, SUBMITTED_DIAGNOSIS

    # Reset global state cleanly so nothing leaks from previous episodes
    ACTIVE_EPISODE = episode
    SUBMITTED_DIAGNOSIS = {}

    # Initialize the conversation with the system instructions and initial alert
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"SCADA Incident Alert: {episode['alert']}"},
    ]
    trace = []
    start_time = time.time()

    print(f"\n==================== {episode['episode_id'].upper()} ({episode['ground_truth']['root_cause']}) ====================")
    print(f"Alert: {episode['alert']}")

    # Run the bounded ReAct reasoning-action loop
    for step in range(1, max_steps + 1):
        response = ollama.chat(
            model=MODEL,
            messages=messages,
            tools=ALL_TOOLS,
            options={"temperature": 0},
        )
        msg = response.message
        messages.append(msg)

        # Exit early if the model replies in plain text without calling a tool
        if not msg.tool_calls:
            trace.append({"step": step, "thought": msg.content, "tool": None})
            print(f"[Step {step}] Thought (no tool): {msg.content}")
            break

        # Dispatch every tool call requested by the model and feed back observations
        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = tc.function.arguments
            print(f"[Step {step}] Action : {fn_name}({fn_args})")

            if fn_name == "read_sensor":
                obs = read_sensor(**fn_args)
            elif fn_name == "get_alarm_log":
                obs = get_alarm_log(**fn_args)
            elif fn_name == "search_manual":
                obs = search_manual(**fn_args)
            elif fn_name == "run_diagnostic":
                obs = run_diagnostic(**fn_args)
            elif fn_name == "submit_diagnosis":
                obs = submit_diagnosis(**fn_args)
            else:
                obs = f"Unknown tool requested: {fn_name}"

            print(f"[Step {step}] Observe: {obs}")
            trace.append({"step": step, "tool": fn_name, "args": fn_args, "observation": obs})
            messages.append({"role": "tool", "content": obs})

        # Stop the episode immediately once submit_diagnosis records a conclusion
        if SUBMITTED_DIAGNOSIS:
            break

    elapsed = round(time.time() - start_time, 2)
    gt = episode["ground_truth"]

    # Grade both root_cause and corrective action using strict exact string matching
    root_cause_correct = SUBMITTED_DIAGNOSIS.get("root_cause") == gt["root_cause"]
    action_correct = SUBMITTED_DIAGNOSIS.get("action") == gt["correct_action"]

    print(
        f"Result ({elapsed}s) -> Root Cause Match: {root_cause_correct} | "
        f"Action Match: {action_correct}"
    )
    print(f"  Submitted: {SUBMITTED_DIAGNOSIS}")
    print(f"  Expected : {gt}")

    return {
        "episode_id": episode["episode_id"],
        "model": MODEL,
        "alert": episode["alert"],
        "submitted": SUBMITTED_DIAGNOSIS,
        "ground_truth": gt,
        "root_cause_correct": root_cause_correct,
        "action_correct": action_correct,
        "num_steps": len(trace),
        "elapsed_sec": elapsed,
        "steps": trace,
    }


# ---------------------------------------------------------------------------
# 5. Gate 2 Verification Runner (5 Diverse Fault Episodes)
# ---------------------------------------------------------------------------
def main() -> None:
    """
    Load data/test_episodes.json, pick 5 episodes representing 5 different fault
    categories, run the 5-tool simulator on each, write results/gate2_logs.json,
    and print the final Gate 2 accuracy summary.
    """
    with open(TEST_DATA_PATH, "r", encoding="utf-8") as f:
        test_episodes = json.load(f)

    # Select 5 episodes with distinct root causes to verify broad tool coverage
    selected = []
    seen_faults = set()
    for ep in test_episodes:
        rc = ep["ground_truth"]["root_cause"]
        if rc not in seen_faults:
            seen_faults.add(rc)
            selected.append(ep)
        if len(selected) == 5:
            break

    # Execute all 5 Gate 2 episodes sequentially
    logs = [run_simulator_episode(ep) for ep in selected]

    rc_hits = sum(1 for item in logs if item["root_cause_correct"])
    act_hits = sum(1 for item in logs if item["action_correct"])

    # Save complete step-by-step traces to results/gate2_logs.json
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = RESULTS_DIR / "gate2_logs.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(logs, f, indent=2)

    print("\n============================================================")
    print(f"GATE 2 SUMMARY ({MODEL}):")
    print(f"  Root-Cause Exact Match : {rc_hits}/{len(logs)}")
    print(f"  Action Exact Match     : {act_hits}/{len(logs)}")
    print(f"  Saved Gate 2 logs to   : {output_path}")
    print("============================================================")


if __name__ == "__main__":
    main()