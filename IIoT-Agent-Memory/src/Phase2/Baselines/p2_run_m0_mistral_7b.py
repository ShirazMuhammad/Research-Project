"""
M0 (No-Memory) Baseline Runner for Mistral-7B.

Evaluates mistral:7b across all 60 frozen IIoT fault episodes with zero cross-episode
memory. Each episode resets the conversation completely, forcing the agent to rely
strictly on the 5 environment tools and the maintenance manual.
"""

import http.client
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_DIR = PROJECT_ROOT / "src" / "Phase2" / "Environment"
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from iiot_logger import EpisodeJSONLLogger, StepTimer
from iiot_scorer import score_episode, score_run
from iiot_tools import IIoTEpisodeEnvironment

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "mistral:7b"
MAX_STEPS_PER_EPISODE = 10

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
                    "test": {"type": "string", "description": "Exact snake_case Diagnostic Probe name from the manual"},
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
                    "root_cause": {
                        "type": "string",
                        "description": "Exact snake_case Fault Root Cause token from the manual table",
                    },
                    "action": {
                        "type": "string",
                        "description": "Exact snake_case Canonical Corrective Action token from the manual table",
                    },
                },
                "required": ["device", "root_cause", "action"],
            },
        },
    },
]

TOOL_PARAM_ORDER: dict[str, list[str]] = {
    "get_alarm_log": ["device"],
    "search_manual": ["query"],
    "read_sensor": ["device", "metric"],
    "run_diagnostic": ["device", "test"],
    "submit_diagnosis": ["device", "root_cause", "action"],
}

SYSTEM_PROMPT = (
    "You are an Industrial IoT (IIoT) diagnostic maintenance agent. "
    "Each episode is independent—you have no memory of earlier episodes.\n\n"
    "AVAILABLE TOOLS (invoke ONLY via the JSON tool-calling API, ONE tool per turn):\n"
    "1. `get_alarm_log` — required argument: `device`\n"
    "2. `search_manual` — required argument: `query` (pass the alarm code such as \"ALM-101\")\n"
    "3. `read_sensor` — required arguments: `device`, `metric`\n"
    "4. `run_diagnostic` — required arguments: `device`, `test` (exact snake_case Diagnostic Probe from manual)\n"
    "5. `submit_diagnosis` — required arguments: `device`, `root_cause`, `action` "
    "(exact snake_case tokens from the manual table)\n\n"
    "WORKFLOW:\n"
    "Step 1: Call `get_alarm_log` for the target device.\n"
    "Step 2: Call `search_manual` with `query` set to the alarm code to retrieve the Master Fault Reference Matrix.\n"
    "Step 3: Call `run_diagnostic` using the exact snake_case `Diagnostic Probe` from the manual.\n"
    "Step 4: Call `submit_diagnosis` using the exact snake_case `Fault Root Cause` and "
    "`Canonical Corrective Action` tokens from the manual.\n\n"
    "STRICT RULES:\n"
    "- Emit ONLY ONE JSON tool call per response. Never write explanations or prose.\n"
    "- Never repeat a tool call you have already executed.\n"
    "- Never call `run_diagnostic` or `submit_diagnosis` before `search_manual` returns the manual."
)


class OllamaChatClient:
    """Persistent HTTP client for fast sequential calls to the local Ollama API."""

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
            "keep_alive": "15m",
            "options": {
                "temperature": 0.0,
                "num_ctx": 4096,
                "num_predict": 140,
            },
        })
        headers = {"Content-Type": "application/json"}

        try:
            self.conn.request("POST", self.path, body=payload, headers=headers)
            response = self.conn.getresponse()
            raw = response.read().decode("utf-8")
        except (http.client.HTTPException, OSError):
            self.conn.close()
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            self.conn.request("POST", self.path, body=payload, headers=headers)
            response = self.conn.getresponse()
            raw = response.read().decode("utf-8")

        return json.loads(raw)

    def close(self) -> None:
        self.conn.close()


def normalize_tool_args(tool_name: str, args: dict | str | None) -> dict:
    """Sanitize None values and map common Mistral-7B parameter aliases to exact schema keys."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return {}
    if not isinstance(args, dict):
        return {}

    cleaned = {str(k): ("" if v is None else v) for k, v in args.items()}

    if tool_name == "search_manual" and "query" not in cleaned:
        for alias in ("alarm_code", "code", "alarm", "keyword", "search", "text"):
            if alias in cleaned and str(cleaned[alias]).strip():
                cleaned = {"query": str(cleaned[alias]).strip()}
                break
    elif tool_name == "run_diagnostic" and "test" not in cleaned:
        for alias in ("probe", "diagnostic", "diagnostic_probe", "test_name"):
            if alias in cleaned and str(cleaned[alias]).strip():
                cleaned["test"] = str(cleaned.pop(alias)).strip()
                break

    return cleaned


def _extract_balanced_json_objects(text: str) -> list[dict]:
    """Scan text for any balanced JSON {...} objects (handles nested arguments dicts reliably)."""
    objs: list[dict] = []
    depth = 0
    start_idx = -1
    in_string = False
    escape = False

    for i, ch in enumerate(text):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue

        if ch == "{":
            if depth == 0:
                start_idx = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start_idx != -1:
                candidate = text[start_idx : i + 1]
                try:
                    parsed = json.loads(candidate)
                    if isinstance(parsed, dict):
                        objs.append(parsed)
                except json.JSONDecodeError:
                    pass
                start_idx = -1

    return objs


def extract_tool_calls(message: dict) -> list[tuple[str, dict]]:
    """
    Parse tool calls from all Mistral-7B emission formats:
    1. Ollama native `tool_calls`
    2. `[TOOL_CALLS]` JSON array
    3. Any balanced JSON object with `"name"` or `"function"` and `"arguments"`/`"parameters"`
    4. `tool_name({"key": "val"})`
    5. Positional/keyword fallback `tool_name(val1, val2)`
    """
    calls: list[tuple[str, dict]] = []

    for tc in message.get("tool_calls") or []:
        fn = tc.get("function", {})
        name = fn.get("name", "")
        args = normalize_tool_args(name, fn.get("arguments", {}))
        if name:
            calls.append((name, args))

    if calls:
        return calls

    content = (message.get("content") or "").strip()
    cleaned = re.sub(r"^\s*\[TOOL_CALLS\]\s*", "", content)
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", cleaned).strip()

    if cleaned.startswith("["):
        try:
            items = json.loads(cleaned)
            if isinstance(items, list):
                for obj in items:
                    if isinstance(obj, dict):
                        name = obj.get("name") or obj.get("function") or ""
                        if isinstance(name, str) and name:
                            args = normalize_tool_args(name, obj.get("arguments", obj.get("parameters", {})))
                            calls.append((name, args))
                if calls:
                    return calls
        except Exception:
            pass

    for obj in _extract_balanced_json_objects(cleaned):
        name = obj.get("name") or obj.get("function") or ""
        if isinstance(name, str) and name:
            raw_args = obj.get("arguments", obj.get("parameters", {}))
            calls.append((name, normalize_tool_args(name, raw_args)))
    if calls:
        return calls

    for match in re.findall(r"\b([a-zA-Z0-9_]+)\s*\(\s*(\{.*?\})\s*\)", cleaned, re.DOTALL):
        try:
            name, raw_args = match
            calls.append((name, normalize_tool_args(name, raw_args)))
        except Exception:
            continue
    if calls:
        return calls

    for match in re.findall(r"\b([a-zA-Z0-9_]+)\s*\(([^()]*)\)", cleaned):
        name, raw_params = match
        if name not in TOOL_PARAM_ORDER:
            continue
        parts = [p.strip() for p in raw_params.split(",") if p.strip()]
        keys = TOOL_PARAM_ORDER[name]
        parsed_args: dict[str, str] = {}
        for idx, part in enumerate(parts):
            if "=" in part:
                k, v = part.split("=", 1)
                parsed_args[k.strip()] = v.strip().strip("\"'")
            elif idx < len(keys):
                parsed_args[keys[idx]] = part.strip("\"'")
        if parsed_args:
            calls.append((name, normalize_tool_args(name, parsed_args)))

    return calls


def run_episode(
    client: OllamaChatClient,
    env: IIoTEpisodeEnvironment,
    episode: dict,
) -> tuple[dict, list[dict], float]:
    """Run a single isolated M0 episode and return (score, step_logs, elapsed_seconds)."""
    initial_obs = env.reset(episode)
    tools = env.get_tool_registry()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "New maintenance alert received. Invoke `get_alarm_log` via the JSON tool API:\n"
                + json.dumps(initial_obs, indent=2)
            ),
        },
    ]

    steps: list[dict] = []
    step_num = 0
    manual_searched = False
    diagnostic_ran = False
    executed_calls: set[tuple[str, str]] = set()

    with StepTimer() as ep_timer:
        while not env.done and step_num < MAX_STEPS_PER_EPISODE:
            with StepTimer() as turn_timer:
                response = client.chat(messages, model=MODEL_NAME)

            msg = response.get("message", {})
            prompt_tokens = int(response.get("prompt_eval_count", 0))
            completion_tokens = int(response.get("eval_count", 0))
            reasoning = (msg.get("thinking") or msg.get("content") or "").strip()

            parsed_calls = extract_tool_calls(msg)

            if not parsed_calls:
                messages.append(msg)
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
                # State-aware nudge without hardcoded get_alarm_log example
                if not manual_searched:
                    next_hint = "Call `get_alarm_log` or `search_manual` now via JSON tool call."
                elif not diagnostic_ran:
                    next_hint = (
                        "Do NOT write prose. Call `run_diagnostic` now using the exact snake_case "
                        "Diagnostic Probe from the manual."
                    )
                else:
                    next_hint = (
                        "Do NOT write prose. Call `submit_diagnosis` now using the exact snake_case "
                        "`root_cause` and `action` from the manual."
                    )
                messages.append({"role": "user", "content": f"Error: No tool call emitted. {next_hint}"})
                continue

            # Enforce strictly 1 tool execution per turn
            tool_name, tool_args = parsed_calls[0]
            step_num += 1
            call_sig = (tool_name, json.dumps(tool_args, sort_keys=True))

            messages.append({
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": tool_name, "arguments": tool_args}}],
            })

            if tool_name not in tools:
                observation = {
                    "error": (
                        f"Unknown tool '{tool_name}'. Allowed tools: "
                        "get_alarm_log, search_manual, read_sensor, run_diagnostic, submit_diagnosis."
                    )
                }
            elif call_sig in executed_calls:
                # Prevent infinite loops repeating the exact same tool call
                next_step = (
                    "run_diagnostic"
                    if (manual_searched and not diagnostic_ran)
                    else ("submit_diagnosis" if diagnostic_ran else "search_manual")
                )
                observation = {
                    "error": (
                        f"Duplicate call: '{tool_name}' with {tool_args} was ALREADY executed. "
                        f"Do NOT repeat it. Proceed directly to `{next_step}`."
                    )
                }
            elif tool_name in ("run_diagnostic", "submit_diagnosis") and not manual_searched:
                observation = {
                    "error": (
                        f"Cannot call '{tool_name}' before consulting the maintenance manual. "
                        "Call `search_manual` with `query` set to the alarm code first."
                    )
                }
            elif any(isinstance(v, str) and not v.strip() for v in tool_args.values()):
                observation = {
                    "error": f"Empty argument in '{tool_name}': {tool_args}. Provide valid non-empty strings."
                }
            else:
                try:
                    observation = tools[tool_name](**tool_args)
                    executed_calls.add(call_sig)
                    if tool_name == "search_manual" and isinstance(observation, dict) and "error" not in observation:
                        manual_searched = True
                    elif tool_name == "run_diagnostic" and isinstance(observation, dict) and "error" not in observation:
                        diagnostic_ran = True
                except (TypeError, AttributeError, ValueError) as exc:
                    observation = {"error": f"Invalid arguments for '{tool_name}': {exc}"}

            steps.append({
                "step": step_num,
                "thought": reasoning,
                "tool": tool_name,
                "args": tool_args,
                "observation": observation,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "step_time_sec": round(turn_timer.elapsed, 4),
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

    log_path = results_dir / "m0_mistral_7b_stream.jsonl"
    summary_path = results_dir / "m0_mistral_7b_summary.json"

    episodes = json.loads(dataset_path.read_text(encoding="utf-8"))
    env = IIoTEpisodeEnvironment()
    logger = EpisodeJSONLLogger(log_path, overwrite=False)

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

    final_records = EpisodeJSONLLogger.load_logs(log_path)
    summary = score_run(all_scores, run_label="M0_no_memory_mistral_7b")
    summary["model"] = MODEL_NAME
    summary["mode"] = "M0_no_memory"
    summary["dataset"] = dataset_path.name
    summary["total_tokens"] = sum(r["tokens"]["total_tokens"] for r in final_records)
    summary["total_elapsed_sec"] = round(sum(r["time"]["elapsed_sec"] for r in final_records), 2)

    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== M0 Mistral-7B Stream Complete ===")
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