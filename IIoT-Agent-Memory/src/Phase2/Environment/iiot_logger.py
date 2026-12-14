import json
import time
from datetime import datetime, timezone
from pathlib import Path


class EpisodeJSONLLogger:
    """
    Writes one JSON line (.jsonl) per completed episode containing:
      - metadata (model, mode, dataset_split, episode_id, timestamp)
      - steps (full step-by-step ReAct trajectory: thought, tool_call, observation, step_time_sec, tokens)
      - tool_calls (flat list of tool names and arguments called)
      - observations (flat list of observations returned by the environment)
      - tokens (prompt_tokens, completion_tokens, total_tokens)
      - time (elapsed_sec, mean_step_sec)
      - score (automatic scorer dictionary from iiot_scorer.score_episode)
    """

    def __init__(self, log_path: Path | str, overwrite: bool = False):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite and self.log_path.exists():
            self.log_path.unlink()

    def build_episode_record(
        self,
        *,
        model: str,
        mode: str,
        dataset_name: str,
        episode: dict,
        steps: list[dict],
        elapsed_sec: float,
        score: dict,
        extra: dict | None = None,
    ) -> dict:
        """Assemble a standardized single-episode record matching the thesis JSONL schema."""
        tool_calls = [
            {
                "step": s.get("step"),
                "tool": s.get("tool"),
                "args": s.get("args", {}),
            }
            for s in steps
            if s.get("tool")
        ]
        observations = [
            {
                "step": s.get("step"),
                "tool": s.get("tool"),
                "observation": s.get("observation"),
            }
            for s in steps
            if "observation" in s
        ]

        prompt_tokens = sum(int(s.get("prompt_tokens", 0)) for s in steps)
        completion_tokens = sum(int(s.get("completion_tokens", 0)) for s in steps)
        total_tokens = prompt_tokens + completion_tokens

        num_steps = len(steps)
        record = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "model": model,
            "mode": mode,
            "dataset": dataset_name,
            "episode_id": episode.get("episode_id", ""),
            "device": episode.get("device", ""),
            "category": episode.get("category", ""),
            "num_steps": num_steps,
            "steps": steps,
            "tool_calls": tool_calls,
            "observations": observations,
            "tokens": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
            },
            "time": {
                "elapsed_sec": round(elapsed_sec, 4),
                "mean_step_sec": round(elapsed_sec / num_steps, 4) if num_steps else 0.0,
            },
            "score": score,
        }
        if extra:
            record["extra"] = extra
        return record

    def log_episode(self, record: dict) -> None:
        """Append one compact JSON object as a single line to the .jsonl log file."""
        line = json.dumps(record, ensure_ascii=False)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    @staticmethod
    def load_logs(log_path: Path | str) -> list[dict]:
        """Read back all JSONL episode records from a log file."""
        path = Path(log_path)
        if not path.exists():
            return []
        records = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records


class StepTimer:
    """Lightweight context manager to measure episode or step wall-clock seconds."""

    def __init__(self):
        self.start_time: float = 0.0
        self.elapsed: float = 0.0

    def __enter__(self):
        self.start_time = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.elapsed = time.perf_counter() - self.start_time


# ----------------------------------------------------------------------
# Quick self-test verifying JSONL schema & round-trip reading (in-memory/temp cleanup)
# ----------------------------------------------------------------------
def main() -> None:
    from iiot_scorer import score_episode
    from iiot_tools import IIoTEpisodeEnvironment

    project_root = Path(__file__).resolve().parents[3]
    episodes_path = project_root / "data" / "Frozen Dataset" / "episodes_60_base.json"
    episodes = json.loads(episodes_path.read_text(encoding="utf-8"))
    ep = episodes[0]

    env = IIoTEpisodeEnvironment()
    obs0 = env.reset(ep)

    steps = []
    with StepTimer() as ep_timer:
        # Step 1: get_alarm_log
        out1 = env.get_alarm_log(obs0["device"])
        steps.append({
            "step": 1,
            "thought": "Check active alarms on Motor-B01.",
            "tool": "get_alarm_log",
            "args": {"device": obs0["device"]},
            "observation": out1,
            "prompt_tokens": 310,
            "completion_tokens": 42,
            "step_time_sec": 0.41,
        })

        # Step 2: submit_diagnosis
        out2 = env.submit_diagnosis(
            device=obs0["device"],
            root_cause="bearing_wear",
            action="replace_bearings_and_realign_shaft",
        )
        steps.append({
            "step": 2,
            "thought": "Submit confirmed bearing_wear diagnosis.",
            "tool": "submit_diagnosis",
            "args": {
                "device": obs0["device"],
                "root_cause": "bearing_wear",
                "action": "replace_bearings_and_realign_shaft",
            },
            "observation": out2,
            "prompt_tokens": 420,
            "completion_tokens": 55,
            "step_time_sec": 0.48,
        })

    ep_score = score_episode(ep, env.submission["submitted"], env.tool_trace)

    # Test building and serializing one JSONL line without leaving stray files
    temp_log = project_root / "src" / "Phase2" / "Environment" / "_selftest_tmp.jsonl"
    logger = EpisodeJSONLLogger(temp_log, overwrite=True)
    record = logger.build_episode_record(
        model="llama3.1:8b",
        mode="no_memory_baseline",
        dataset_name="episodes_60_base.json",
        episode=ep,
        steps=steps,
        elapsed_sec=ep_timer.elapsed,
        score=ep_score,
    )
    logger.log_episode(record)
    loaded = EpisodeJSONLLogger.load_logs(temp_log)
    temp_log.unlink(missing_ok=True)

    print("=== JSONL Logger Self-Test ===")
    print(f"Lines written & verified : {len(loaded)}")
    print(f"Keys in JSONL record     : {list(loaded[0].keys())}")
    print(f"Tokens summary           : {loaded[0]['tokens']}")
    print(f"Time summary             : {loaded[0]['time']}")
    print(f"Episode solved           : {loaded[0]['score']['episode_solved']}")


if __name__ == "__main__":
    main()