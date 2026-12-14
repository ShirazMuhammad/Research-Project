import json
import re
from pathlib import Path


class IIoTEpisodeEnvironment:
    """
    Deterministic 5-tool environment backed by the frozen Phase 2 episode files
    and Maintenance_manual.md.
    """

    def __init__(self, manual_path: Path | None = None):
        project_root = Path(__file__).resolve().parents[3]
        frozen_dir = project_root / "data" / "Frozen Dataset"
        self.manual_path = manual_path or (frozen_dir / "Maintenance_manual.md")
        self.manual_sections = self._load_manual_sections(self.manual_path)

        self.episode: dict = {}
        self.done: bool = False
        self.submission: dict | None = None
        self.tool_trace: list[dict] = []

    @staticmethod
    def _load_manual_sections(manual_path: Path) -> list[dict]:
        """Split Maintenance_manual.md into heading-delimited sections for snippet search."""
        text = manual_path.read_text(encoding="utf-8")
        sections = []
        current_title = "General Overview"
        current_lines = []

        for line in text.splitlines():
            if line.startswith("## ") or line.startswith("### "):
                if current_lines:
                    sections.append({
                        "title": current_title,
                        "content": "\n".join(current_lines).strip(),
                    })
                current_title = line.lstrip("#").strip()
                current_lines = [line]
            else:
                current_lines.append(line)

        if current_lines:
            sections.append({
                "title": current_title,
                "content": "\n".join(current_lines).strip(),
            })
        return sections

    def reset(self, episode: dict) -> dict:
        """Load a new episode and return the initial observation (without ground_truth)."""
        self.episode = episode
        self.done = False
        self.submission = None
        self.tool_trace = []

        return {
            "episode_id": episode["episode_id"],
            "device": episode["device"],
            "category": episode["category"],
            "alert": episode["alert"],
            "operator_notes": episode["operator_notes"],
            "available_metrics": list(episode["sensors"].keys()),
        }

    def _record(self, tool_name: str, args: dict, output: dict) -> dict:
        self.tool_trace.append({"tool": tool_name, "args": args, "output": output})
        return output

    # ------------------------------------------------------------------
    # 1. read_sensor(device, metric)
    # ------------------------------------------------------------------
    def read_sensor(self, device: str, metric: str) -> dict:
        if device != self.episode["device"]:
            return self._record(
                "read_sensor",
                {"device": device, "metric": metric},
                {"error": f"Unknown device '{device}'. Active alert is on '{self.episode['device']}'."},
            )

        sensors = self.episode.get("sensors", {})
        if metric not in sensors:
            return self._record(
                "read_sensor",
                {"device": device, "metric": metric},
                {
                    "error": f"Metric '{metric}' not found on {device}.",
                    "available_metrics": list(sensors.keys()),
                },
            )

        return self._record(
            "read_sensor",
            {"device": device, "metric": metric},
            {
                "device": device,
                "metric": metric,
                "unit": self.episode.get("units", {}).get(metric, ""),
                "timestamps": self.episode.get("timestamps", []),
                "values": sensors[metric],
            },
        )

    # ------------------------------------------------------------------
    # 2. get_alarm_log(device)
    # ------------------------------------------------------------------
    def get_alarm_log(self, device: str) -> dict:
        if device != self.episode["device"]:
            return self._record(
                "get_alarm_log",
                {"device": device},
                {"error": f"Unknown device '{device}'. Active alert is on '{self.episode['device']}'."},
            )

        return self._record(
            "get_alarm_log",
            {"device": device},
            {
                "device": device,
                "alarms": self.episode.get("alarm_logs", []),
            },
        )

    # ------------------------------------------------------------------
    # 3. search_manual(query)
    # ------------------------------------------------------------------
    def search_manual(self, query: str, top_k: int = 2) -> dict:
        tokens = [t for t in re.findall(r"[a-z0-9_-]+", query.lower()) if len(t) > 2]
        if not tokens:
            return self._record(
                "search_manual",
                {"query": query},
                {"query": query, "snippets": []},
            )

        scored = []
        for sec in self.manual_sections:
            haystack = (sec["title"] + "\n" + sec["content"]).lower()
            score = sum(haystack.count(tok) for tok in tokens)
            if any(tok in sec["title"].lower() for tok in tokens):
                score += 3  # boost exact title/code match
            if score > 0:
                scored.append((score, sec))

        scored.sort(key=lambda x: x[0], reverse=True)
        snippets = [
            {
                "section": sec["title"],
                "excerpt": sec["content"][:3500],
            }
            for _, sec in scored[:top_k]
        ]

        return self._record(
            "search_manual",
            {"query": query},
            {"query": query, "snippets": snippets},
        )

    # ------------------------------------------------------------------
    # 4. run_diagnostic(device, test)
    # ------------------------------------------------------------------
    def run_diagnostic(self, device: str, test: str) -> dict:
        if device != self.episode["device"]:
            return self._record(
                "run_diagnostic",
                {"device": device, "test": test},
                {"error": f"Unknown device '{device}'. Active alert is on '{self.episode['device']}'."},
            )

        probe = self.episode.get("diagnostic_probe", {})
        expected_test = probe.get("test_name", "")

        if test.strip() == expected_test:
            result_payload = {
                "device": device,
                "test": test,
                "status": "COMPLETED",
                "result": probe.get("result", ""),
            }
        else:
            result_payload = {
                "device": device,
                "test": test,
                "status": "NO_ANOMALY_OR_INAPPLICABLE",
                "result": f"Test '{test}' returned nominal baseline or is not applicable for this fault signature.",
            }

        return self._record("run_diagnostic", {"device": device, "test": test}, result_payload)

    # ------------------------------------------------------------------
    # 5. submit_diagnosis(device, root_cause, action)
    # ------------------------------------------------------------------
    def submit_diagnosis(self, device: str, root_cause: str, action: str) -> dict:
        gt = self.episode.get("ground_truth", {})
        device_ok = device.strip() == gt.get("device", "")
        cause_ok = root_cause.strip() == gt.get("root_cause", "")
        action_ok = action.strip() == gt.get("correct_action", "")

        self.done = True
        self.submission = {
            "submitted": {
                "device": device.strip(),
                "root_cause": root_cause.strip(),
                "action": action.strip(),
            },
            "ground_truth": gt,
            "device_correct": device_ok,
            "root_cause_correct": cause_ok,
            "action_correct": action_ok,
            "episode_solved": bool(device_ok and cause_ok and action_ok),
            "tool_calls_count": len(self.tool_trace) + 1,
        }

        return self._record(
            "submit_diagnosis",
            {"device": device, "root_cause": root_cause, "action": action},
            {
                "status": "EPISODE_TERMINATED",
                "episode_id": self.episode["episode_id"],
                "evaluation": self.submission,
            },
        )

    def get_tool_registry(self) -> dict:
        """Return a name -> callable map for easy dispatch inside a ReAct agent loop."""
        return {
            "read_sensor": self.read_sensor,
            "get_alarm_log": self.get_alarm_log,
            "search_manual": self.search_manual,
            "run_diagnostic": self.run_diagnostic,
            "submit_diagnosis": self.submit_diagnosis,
        }


# ----------------------------------------------------------------------
# Quick self-test on episode 1 of episodes_60_base.json
# ----------------------------------------------------------------------
def main() -> None:
    project_root = Path(__file__).resolve().parents[3]
    episodes_path = project_root / "data" / "Frozen Dataset" / "episodes_60_base.json"
    episodes = json.loads(episodes_path.read_text(encoding="utf-8"))

    env = IIoTEpisodeEnvironment()
    obs = env.reset(episodes[0])

    print("=== Initial Episode Observation ===")
    print(json.dumps(obs, indent=2))

    print("\n1. get_alarm_log:")
    print(json.dumps(env.get_alarm_log(obs["device"]), indent=2))

    print("\n2. read_sensor:")
    first_metric = obs["available_metrics"][0]
    print(json.dumps(env.read_sensor(obs["device"], first_metric), indent=2))

    print("\n3. search_manual:")
    print(json.dumps(env.search_manual("ALM-101 HIGH_VIBRATION"), indent=2))

    print("\n4. run_diagnostic:")
    print(json.dumps(env.run_diagnostic(obs["device"], "vibration_spectrum"), indent=2))

    print("\n5. submit_diagnosis:")
    result = env.submit_diagnosis(
        device=obs["device"],
        root_cause="bearing_wear",
        action="replace_bearings_and_realign_shaft",
    )
    print(json.dumps(result, indent=2))
    print(f"\nEpisode done flag: {env.done}")


if __name__ == "__main__":
    main()