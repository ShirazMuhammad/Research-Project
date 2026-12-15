"""
Unified Phase 3 Episode Runner (Supports M0, M1, M2, M3, M4).

Connects any BaseMemoryModule implementation to the frozen Phase 2 IIoT environment,
executes the ReAct tool-calling loop via local Ollama inference, logs retrieved memory
IDs per episode, and saves the updated memory store to disk after every episode.
"""

import http.client
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_DIR = PROJECT_ROOT / "src" / "Phase2" / "Environment"
MEM_DIR = PROJECT_ROOT / "src" / "Phase3" / "Memory"

for p in (str(ENV_DIR), str(MEM_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from iiot_logger import EpisodeJSONLLogger, StepTimer
from iiot_scorer import score_episode, score_run
from iiot_tools import IIoTEpisodeEnvironment

from base_memory import BaseMemoryModule
from m0_none import NoMemory
from m1_sliding_window import SlidingWindowMemory
from m2_running_summary import RunningSummaryMemory
from m3_vector_store import VectorEpisodicMemory
from m4_experiential_lessons import ExperientialLessonsMemory

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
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
    "You are an Industrial IoT (IIoT) diagnostic maintenance agent.\n"
    "You may receive [PAST TROUBLESHOOTING MEMORY] retrieved from earlier episodes. "
    "Use it as a helpful prior, but ALWAYS verify the active device's live telemetry and "
    "canonical snake_case identifiers using your tools before submitting.\n"
    "Workflow:\n"
    "1. Check get_alarm_log(device) and read_sensor(device, metric).\n"
    "2. Query search_manual(query) with the alarm code or symptoms to confirm the exact "
    "snake_case root_cause, diagnostic probe name, and snake_case action.\n"
    "3. Confirm with run_diagnostic(device, test).\n"
    "4. Call submit_diagnosis(device, root_cause, action) to close the episode.\n"
    "Act strictly through JSON tool calls without prose commentary. /no_think"
)


def build_memory_module(memory_key: str, model_name: str) -> BaseMemoryModule:
    """Factory returning the requested Phase 3 memory module (M0 - M4)."""
    key = memory_key.strip().lower()
    if key == "m0":
        return NoMemory()
    if key == "m1":
        return SlidingWindowMemory(window_size=3)
    if key == "m2":
        return RunningSummaryMemory(model_name=model_name, target_words=300)
    if key == "m3":
        return VectorEpisodicMemory(embed_model="nomic-embed-text", top_k=3)
    if key == "m4":
        return ExperientialLessonsMemory(model_name=model_name, top_k=3)
    raise ValueError(f"Unsupported memory_key '{memory_key}'. Expected one of: m0, m1, m2, m3, m4.")


class OllamaChatClient:
    """Persistent HTTP client for low-overhead sequential calls to the local Ollama API."""

    def __init__(self, endpoint_url: str = OLLAMA_CHAT_URL, timeout: int = 180):
        parsed = urlparse(endpoint_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 11434
        self.path = parsed.path or "/api/chat"
        self.timeout = timeout
        self.conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)

    def chat(self, messages: list[dict], model: str) -> dict:
        body: dict = {
            "model": model,
            "messages": messages,
            "tools": TOOLS_SCHEMA,
            "stream": False,
            "keep_alive": "15m",
            "options": {
                "temperature": 0.0,
                "num_ctx": 3584,
                "num_predict": 256,
            },
        }
        if model.startswith("qwen3"):
            body["think"] = False

        payload = json.dumps(body)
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


def extract_tool_calls(message: dict) -> list[tuple[str, dict]]:
    """Parse tool calls from Ollama's structured field, falling back to inline JSON objects."""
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


def run_single_episode(
    client: OllamaChatClient,
    env: IIoTEpisodeEnvironment,
    memory: BaseMemoryModule,
    episode: dict,
    model_name: str,
) -> tuple[dict, list[dict], float, list[str], dict]:
    """
    Execute one episode with memory retrieval before the loop and memory update after.

    Returns:
        (ep_score, steps, elapsed_sec, retrieved_memory_ids, memory_update_info)
    """
    initial_obs = env.reset(episode)
    tools = env.get_tool_registry()

    with StepTimer() as ep_timer:
        # Hook 1: Retrieve relevant memories BEFORE the ReAct loop starts
        memory_block, retrieved_ids = memory.retrieve(initial_obs)

        user_prompt = ""
        if memory_block:
            user_prompt += memory_block + "\n\n"
        user_prompt += (
            "New maintenance alert received. Investigate and resolve:\n"
            + json.dumps(initial_obs, indent=2)
        )

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        steps: list[dict] = []
        step_num = 0

        while not env.done and step_num < MAX_STEPS_PER_EPISODE:
            with StepTimer() as turn_timer:
                response = client.chat(messages, model=model_name)

            msg = response.get("message", {})
            prompt_tokens = int(response.get("prompt_eval_count", 0))
            completion_tokens = int(response.get("eval_count", 0))
            reasoning = (msg.get("thinking") or msg.get("content") or "").strip()

            messages.append(msg)
            parsed_calls = extract_tool_calls(msg)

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
                elif any(v is None for v in tool_args.values()):
                    null_keys = [k for k, v in tool_args.items() if v is None]
                    observation = {
                        "error": (
                            f"Null argument(s) {null_keys} passed to '{tool_name}'. "
                            "All required string parameters must be non-null strings."
                        )
                    }
                else:
                    try:
                        observation = tools[tool_name](**tool_args)
                    except (TypeError, AttributeError) as exc:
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

        # Hook 2: Update memory store AFTER episode completes and is graded
        update_info = memory.update(episode=episode, steps=steps, score=ep_score)

    return ep_score, steps, ep_timer.elapsed, retrieved_ids, update_info


def run_condition(
    *,
    model_name: str,
    memory_key: str,
    dataset_path: Path,
    output_dir: Path,
    max_episodes: int | None = None,
    prefix: str = "",
) -> dict:
    """Run a full or sliced stream for one (model, memory_mode) pair with crash-safe resume."""
    output_dir.mkdir(parents=True, exist_ok=True)
    model_slug = re.sub(r"[^a-zA-Z0-9]+", "_", model_name).strip("_").lower()
    mem_slug = memory_key.strip().lower()
    tag = f"{prefix}{mem_slug}_{model_slug}"

    log_path = output_dir / f"{tag}_stream.jsonl"
    summary_path = output_dir / f"{tag}_summary.json"
    memory_store_path = output_dir / f"{tag}_memory_store.json"

    episodes = json.loads(dataset_path.read_text(encoding="utf-8"))
    if max_episodes is not None:
        episodes = episodes[:max_episodes]

    env = IIoTEpisodeEnvironment()
    memory = build_memory_module(memory_key, model_name=model_name)
    logger = EpisodeJSONLLogger(log_path, overwrite=False)

    # Crash-safe resume: reload completed episodes and saved memory store
    existing_records = EpisodeJSONLLogger.load_logs(log_path)
    completed_ids = {rec["episode_id"] for rec in existing_records}
    all_scores = [rec["score"] for rec in existing_records]
    if completed_ids and memory_store_path.exists():
        memory.load(memory_store_path)

    print(
        f"\n=== Condition: {memory.mode_name} | Model: {model_name} | "
        f"Dataset: {dataset_path.name} ({len(episodes)} eps) ==="
    )
    if completed_ids:
        print(f"Resuming from checkpoint: {len(completed_ids)}/{len(episodes)} already done.")

    client = OllamaChatClient(OLLAMA_CHAT_URL)
    try:
        for idx, episode in enumerate(episodes, start=1):
            ep_id = episode["episode_id"]
            if ep_id in completed_ids:
                continue

            ep_score, steps, elapsed_sec, retrieved_ids, update_info = run_single_episode(
                client=client,
                env=env,
                memory=memory,
                episode=episode,
                model_name=model_name,
            )

            # Hook 3: Persist memory store and log retrieved memories after every episode
            memory.save(memory_store_path)
            record = logger.build_episode_record(
                model=model_name,
                mode=memory.mode_name,
                dataset_name=dataset_path.name,
                episode=episode,
                steps=steps,
                elapsed_sec=elapsed_sec,
                score=ep_score,
                extra={
                    "retrieved_memories": retrieved_ids,
                    "memory_update": update_info,
                },
            )
            logger.log_episode(record)
            all_scores.append(ep_score)

            status = "SOLVED" if ep_score["episode_solved"] else "FAILED"
            print(
                f"[{idx:02d}/{len(episodes)}] {ep_id:<24} | {status:<6} | "
                f"mem_in={len(retrieved_ids)} | steps={record['num_steps']} | "
                f"tokens={record['tokens']['total_tokens']} | time={elapsed_sec:.2f}s"
            )
    finally:
        client.close()

    final_records = EpisodeJSONLLogger.load_logs(log_path)
    summary = score_run(all_scores, run_label=tag)
    summary["model"] = model_name
    summary["mode"] = memory.mode_name
    summary["memory_key"] = mem_slug.upper()
    summary["dataset"] = dataset_path.name
    summary["total_tokens"] = sum(r["tokens"]["total_tokens"] for r in final_records)
    summary["total_elapsed_sec"] = round(sum(r["time"]["elapsed_sec"] for r in final_records), 2)
    summary["memory_store_file"] = memory_store_path.name

    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary