import json
import re
from pathlib import Path


def has_exact_token(text: str, token: str) -> bool:
    """Match a token cleanly without matching inside unrelated words/identifiers."""
    pattern = r"(?<![A-Za-z0-9_-])" + re.escape(token) + r"(?![A-Za-z0-9_-])"
    return re.search(pattern, text) is not None


def split_into_sections(markdown_text: str) -> dict[str, str]:
    """Group manual text under each heading so we can check per-fault coverage."""
    sections: dict[str, str] = {"__preamble__": ""}
    current_key = "__preamble__"

    for line in markdown_text.splitlines():
        if line.lstrip().startswith("#"):
            current_key = line.strip()
            sections[current_key] = line + "\n"
        else:
            sections[current_key] = sections.get(current_key, "") + line + "\n"

    return sections


def main() -> None:
    # Resolve the repo root from src/Phase2/Frozen Dataset/verify_manual.py
    project_root = Path(__file__).resolve().parents[3]
    frozen_dir = project_root / "data" / "Frozen Dataset"

    episodes_path = frozen_dir / "episodes_60_base.json"
    manual_path = frozen_dir / "Maintenance_manual.md"

    episodes = json.loads(episodes_path.read_text(encoding="utf-8"))
    manual_text = manual_path.read_text(encoding="utf-8")
    sections = split_into_sections(manual_text)

    # Collect ground-truth expectations across all 60 base episodes
    expected_actions = {
        ep["ground_truth"]["root_cause"]: ep["ground_truth"]["correct_action"]
        for ep in episodes
    }
    expected_probes_by_cause = {
        ep["ground_truth"]["root_cause"]: ep["diagnostic_probe"]["test_name"]
        for ep in episodes
    }
    expected_codes = sorted(
        {
            log["code"].split(":")[0].strip()
            for ep in episodes
            for log in ep.get("alarm_logs", [])
        }
    )

    # 1. Check global presence of root causes, actions, alarm codes, and probes
    missing_causes = [rc for rc in expected_actions if not has_exact_token(manual_text, rc)]
    missing_actions = [
        act for act in expected_actions.values() if not has_exact_token(manual_text, act)
    ]
    missing_codes = [code for code in expected_codes if not has_exact_token(manual_text, code)]
    missing_probes = [
        probe
        for probe in sorted(set(expected_probes_by_cause.values()))
        if not has_exact_token(manual_text, probe)
    ]

    # 2. Check that each fault's root_cause, probe, and action co-occur in at least one section
    unpaired_faults = []
    for cause, action in sorted(expected_actions.items()):
        probe = expected_probes_by_cause[cause]
        paired_somewhere = any(
            has_exact_token(sec_text, cause)
            and has_exact_token(sec_text, action)
            and has_exact_token(sec_text, probe)
            for sec_text in sections.values()
        )
        if not paired_somewhere:
            unpaired_faults.append(f"{cause} (probe={probe}, action={action})")

    # 3. Check for accidental test-set leakage (episode IDs, occurrence suffixes, or device names)
    leaked_episode_ids = [
        ep["episode_id"] for ep in episodes if has_exact_token(manual_text, ep["episode_id"])
    ]
    leaked_devices = sorted(
        {ep["device"] for ep in episodes if has_exact_token(manual_text, ep["device"])}
    )
    occ_matches = sorted(set(re.findall(r"\bocc\d+\b", manual_text, flags=re.IGNORECASE)))

    word_count = len(manual_text.split())
    estimated_pages_at_450w = round(word_count / 450, 1)

    print("=== Maintenance Manual Verification ===")
    print(f"Manual file          : {manual_path}")
    print(f"Word count           : {word_count} (~{estimated_pages_at_450w} pages at ~450 words/page)")
    print(f"Missing root causes  : {missing_causes}")
    print(f"Missing actions      : {missing_actions}")
    print(f"Missing alarm codes  : {missing_codes}")
    print(f"Missing probe names  : {missing_probes}")
    print(f"Unpaired fault rules : {unpaired_faults}")
    print(f"Leaked episode_ids   : {leaked_episode_ids}")
    print(f"Leaked device names  : {leaked_devices}")
    print(f"Occurrence tags (occ): {occ_matches}")


if __name__ == "__main__":
    main()