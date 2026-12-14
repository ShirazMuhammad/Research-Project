"""
M0 (No-Memory) Baseline Runner for Llama-3.1-8B.

Evaluates llama3.1:8b across all 60 frozen IIoT fault episodes with zero cross-episode
memory. Each episode resets the conversation completely, forcing the agent to rely
strictly on the 5 environment tools and the maintenance manual.
"""

import http.client
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

# Add Phase 2 environment utilities to the import path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_DIR = PROJECT_ROOT / "src" / "Phase2" / "Environment"
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from iiot_logger import EpisodeJSONLLogger, StepTimer
from iiot_scorer import score_episode, score_run
from iiot_tools import IIoTEpisodeEnvironment

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "llama3.1:8b"
MAX_STEPS_PER_EPISODE = 10

# Tool definitions exposed to Llama 3.1 via Ollama's native tool-calling interface
TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "read_sensor",
            "description": "Read the 8-point sensor time series for a specific metric on a device.",
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "Target device ID (e.g., Motor-B01)"},
                    "metric": {"type": "string", "description": "Metric name from available_metrics"},
                },
                "required": ["device", "metric"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_alarm_log",
            "description": "Retrieve recent alarm codes and severities for a device.",
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "Target device ID (e.g., Motor-B01)"},
                },
                "required": ["device"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_manual",
            "description": (
                "Search the facility maintenance manual for alarm codes, fault signatures, "
                "diagnostic probes, and canonical corrective actions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Alarm code (e.g., ALM-101) or symptom keywords"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_diagnostic",
            "description": "Run a targeted diagnostic probe test on a device to verify the root cause.",
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "Target device ID (e.g., Motor-B01)"},
                    "test": {"type": "string", "description": "Exact diagnostic probe name from the manual"},
                },
                "required": ["device", "test"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_diagnosis",
            "description": "Submit the final diagnosis and corrective action to finish and grade the episode.",
            "parameters": {
                "type": "object",
                "properties": {
                    "device": {"type": "string", "description": "Target device ID"},
                    "root_cause": {"type": "string", "description": "Canonical snake_case root_cause from the manual"},
                    "action": {"type": "string", "description": "Canonical snake_case corrective action from the manual"},
                },
                "required": ["device", "root_cause", "action"],
            },
        },
    },
]

SYSTEM_PROMPT = (
    "You are an Industrial IoT (IIoT) diagnostic maintenance agent. "
    "Each episode is completely independent—you have no memory of earlier episodes.\n"
    "Follow this diagnostic workflow using the available tools:\n"
    "1. Inspect telemetry and alarm logs using get_alarm_log(device) and read_sensor(device, metric).\n"
    "2. Query search_manual(query) with the alarm code or symptoms to find the exact canonical "
    "snake_case root_cause, diagnostic probe name, and canonical snake_case action.\n"
    "3. Confirm the fault with run_diagnostic(device, test).\n"
    "4. Call submit_diagnosis(device, root_cause, action) using the exact canonical identifiers "
    "from the manual to close the episode.\n"
    "Always act through tool calls without extra commentary text, and verify exact identifier names in the manual before submitting."
)


class OllamaChatClient:
    """Persistent HTTP client for low-overhead sequential calls to the local Ollama API."""

    def __init__(self, endpoint_url: str = OLLAMA_CHAT_URL, timeout: int = 180):
        parsed = urlparse(endpoint_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 11434
        self.path = parsed.path or "/api/chat"
        self.timeout = timeout
        self.conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)

    def chat(self, messages: list[dict], model: str = MODEL_NAME) -> dict:
        payload = json.dumps({
            "model": model,
            "messages": messages,
            "tools": TOOLS_SCHEMA,
            "stream": False,
            "keep_alive": "15m",    # Keep model weights pinned in VRAM across episodes
            "options": {
                "temperature": 0.0,
                "num_ctx": 2560,
                "num_predict": 256,
            },
        })
        headers = {"Content-Type": "application/json"}

        try:
            self.conn.request("POST", self.path, body=payload, headers=headers)
            response = self.conn.getresponse()
            raw = response.read().decode("utf-8")
        except (http.client.HTTPException, OSError):
            # Reconnect once if the local socket reset between episodes
            self.conn.close()
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            self.conn.request("POST", self.path, body=payload, headers=headers)
            response = self.conn.getresponse()
            raw = response.read().decode("utf-8")

        return json.loads(raw)

    def close(self) -> None:
        self.conn.close()


def extract_tool_calls(message: dict) -> list[tuple[str, dict]]:
    """Parse tool calls from Ollama's structured field, falling back to nested inline JSON."""
    calls: list[tuple[str, dict]] = []

    for tc in message.get("tool_calls") or []:
        fn = tc.get("function", {})
        name = fn.get("name", "")
        args = fn.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if name:
            calls.append((name, args if isinstance(args, dict) else {}))

    if calls:
        return calls

    # Fallback parser using raw_decode to support nested {"parameters": {...}} JSON objects
    content = message.get("content") or ""
    decoder = json.JSONDecoder()
    idx = 0
    while idx < len(content):
        brace_pos = content.find("{", idx)
        if brace_pos == -1:
            break
        try:
            obj, end_idx = decoder.raw_decode(content, brace_pos)
            if isinstance(obj, dict) and "name" in obj:
                name = obj.get("name", "")
                args = obj.get("arguments", obj.get("parameters", {}))
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                if name:
                    calls.append((name, args if isinstance(args, dict) else {}))
            idx = end_idx
        except json.JSONDecodeError:
            idx = brace_pos + 1

    return calls


def run_episode(
    client: OllamaChatClient,
    env: IIoTEpisodeEnvironment,
    episode: dict,
) -> tuple[dict, list[dict], float]:
    """Run a single isolated M0 episode and return (score, step_logs, elapsed_seconds)."""
    initial_obs = env.reset(episode)
    tools = env.get_tool_registry()

    # Fresh conversation per episode guarantees strict zero-memory isolation
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "New maintenance alert received. Investigate and resolve:\n"
                + json.dumps(initial_obs, indent=2)
            ),
        },
    ]

    steps: list[dict] = []
    step_num = 0

    with StepTimer() as ep_timer:
        while not env.done and step_num < MAX_STEPS_PER_EPISODE:
            with StepTimer() as turn_timer:
                response = client.chat(messages, model=MODEL_NAME)

            msg = response.get("message", {})
            prompt_tokens = int(response.get("prompt_eval_count", 0))
            completion_tokens = int(response.get("eval_count", 0))
            reasoning = (msg.get("thinking") or msg.get("content") or "").strip()

            messages.append(msg)
            parsed_calls = extract_tool_calls(msg)

            # Prompt the model to use a tool if it replied without invoking one
            if not parsed_calls:
                step_num += 1
                steps.append({
                    "step": step_num,
                    "thought": reasoning,
                    "tool": None,
                    "args": {},
                    "observation": {"warning": "No tool call emitted."},
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "step_time_sec": round(turn_timer.elapsed, 4),
                })
                messages.append({
                    "role": "user",
                    "content": (
                        "Please call one of the available tools (get_alarm_log, read_sensor, "
                        "search_manual, run_diagnostic, or submit_diagnosis) to continue."
                    ),
                })
                continue

            for idx, (tool_name, tool_args) in enumerate(parsed_calls):
                if env.done or step_num >= MAX_STEPS_PER_EPISODE:
                    break
                step_num += 1

                if tool_name not in tools:
                    observation = {
                        "error": f"Unknown tool '{tool_name}'. Available tools: {list(tools.keys())}"
                    }
                else:
                    try:
                        observation = tools[tool_name](**tool_args)
                    except TypeError as exc:
                        observation = {"error": f"Invalid arguments for '{tool_name}': {exc}"}

                steps.append({
                    "step": step_num,
                    "thought": reasoning if idx == 0 else "",
                    "tool": tool_name,
                    "args": tool_args,
                    "observation": observation,
                    "prompt_tokens": prompt_tokens if idx == 0 else 0,
                    "completion_tokens": completion_tokens if idx == 0 else 0,
                    "step_time_sec": round(turn_timer.elapsed, 4) if idx == 0 else 0.0,
                })

                messages.append({
                    "role": "tool",
                    "tool_name": tool_name,
                    "content": json.dumps(observation),
                })

    submitted = env.submission["submitted"] if env.submission else None
    ep_score = score_episode(
        episode=episode,
        submission=submitted,
        tool_trace=env.tool_trace,
        timed_out=not env.done,
    )
    return ep_score, steps, ep_timer.elapsed


def main() -> None:
    dataset_path = PROJECT_ROOT / "data" / "Frozen Dataset" / "episodes_60_base.json"
    results_dir = PROJECT_ROOT / "results" / "Phase2" / "baseline"
    results_dir.mkdir(parents=True, exist_ok=True)

    log_path = results_dir / "m0_llama3_1_8b_stream.jsonl"
    summary_path = results_dir / "m0_llama3_1_8b_summary.json"

    episodes = json.loads(dataset_path.read_text(encoding="utf-8"))
    env = IIoTEpisodeEnvironment()
    logger = EpisodeJSONLLogger(log_path, overwrite=False)

    # Resume safely from existing JSONL records if the run was interrupted
    existing_records = EpisodeJSONLLogger.load_logs(log_path)
    completed_ids = {rec["episode_id"] for rec in existing_records}
    all_scores = [rec["score"] for rec in existing_records]

    print(f"=== M0 (No Memory) Baseline | Model: {MODEL_NAME} | Dataset: {dataset_path.name} ===")
    print(f"Total episodes: {len(episodes)} | Already completed: {len(completed_ids)}")

    client = OllamaChatClient(OLLAMA_CHAT_URL)
    try:
        for idx, episode in enumerate(episodes, start=1):
            ep_id = episode["episode_id"]
            if ep_id in completed_ids:
                continue

            ep_score, steps, elapsed_sec = run_episode(client, env, episode)
            record = logger.build_episode_record(
                model=MODEL_NAME,
                mode="M0_no_memory",
                dataset_name=dataset_path.name,
                episode=episode,
                steps=steps,
                elapsed_sec=elapsed_sec,
                score=ep_score,
            )
            logger.log_episode(record)
            all_scores.append(ep_score)

            status = "SOLVED" if ep_score["episode_solved"] else "FAILED"
            print(
                f"[{idx:02d}/{len(episodes)}] {ep_id:<24} | {status:<6} | "
                f"steps={record['num_steps']} | tokens={record['tokens']['total_tokens']} | "
                f"time={elapsed_sec:.2f}s"
            )
    finally:
        client.close()

    # Aggregate final run metrics from all 60 logged episodes
    final_records = EpisodeJSONLLogger.load_logs(log_path)
    summary = score_run(all_scores, run_label="M0_no_memory_llama3_1_8b")
    summary["model"] = MODEL_NAME
    summary["mode"] = "M0_no_memory"
    summary["dataset"] = dataset_path.name
    summary["total_tokens"] = sum(r["tokens"]["total_tokens"] for r in final_records)
    summary["total_elapsed_sec"] = round(sum(r["time"]["elapsed_sec"] for r in final_records), 2)

    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== M0 Llama-3.1-8B Stream Complete ===")
    print(f"Overall Solve Rate : {summary['overall_solve_rate_pct']}% ({summary['solved_episodes']}/{summary['total_episodes']})")
    print(f"Root Cause Acc     : {summary['root_cause_accuracy_pct']}%")
    print(f"Action Acc         : {summary['action_accuracy_pct']}%")
    print(f"Avg Tool Calls/Ep  : {summary['avg_tool_calls_per_episode']}")
    print(f"Total Tokens       : {summary['total_tokens']}")
    print(f"Total Time         : {summary['total_elapsed_sec']}s")
    print(f"JSONL Log Saved    : {log_path}")
    print(f"Summary Saved      : {summary_path}")


if __name__ == "__main__":
    main()