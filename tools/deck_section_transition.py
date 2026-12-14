"""Validate the actual GPU section selection during the train/menu/street route."""
import argparse
import json
import re
from pathlib import Path


def review_label_pair(suite, runs):
    """Require a known, stable and opposite label policy over the measured route."""
    observed = []
    for run in runs:
        folder = suite / run["name"]
        manifest_path = folder / "manifest.json"
        events_path = folder / "section-events.json"
        if not manifest_path.exists() or not events_path.exists():
            return dict(passed=False, reason="Missing manifest or section events", run=run["name"])
        manifest = json.loads(manifest_path.read_bytes())
        initial = None
        changes = []
        for row in json.loads(events_path.read_bytes()):
            if "SectionProfile:" not in row["event"]:
                continue
            match = re.fullmatch(r"SectionProfile: name=(.*?) timer_labels=([01])(?: guarded_copy=[01] direct_copy=[01])?", row["event"])
            if not match or row["phase"] not in ("setup", "capture"):
                return dict(passed=False, reason="Invalid section event", run=run["name"])
            state = (match[1], int(match[2]))
            if row["phase"] == "setup":
                initial = state
            else:
                changes.append(state)
        if manifest.get("status") != "captured" or not initial or not initial[0] or any(state != initial for state in changes):
            return dict(passed=False, reason="No confirmed single section throughout capture", run=run["name"])
        env = manifest["overrides"]
        expected_section = manifest["route"].get("expected_start_section")
        if (expected_section and expected_section != initial[0]) or initial[0] in env.get("GOW3_QUIET_LABEL_LEVEL", "").split(","):
            return dict(passed=False, reason="Different section or adaptive label policy", run=run["name"])
        observed.append(initial)
    passed = len(observed) == 2 and observed[0][0] == observed[1][0] and observed[0][1] != observed[1][1]
    return dict(observed=observed, passed=passed)


def review(folder, section=None):
    events = json.loads((folder / "section-events.json").read_bytes())
    states = []
    copy_states = []
    malformed = []
    for row in events:
        match = re.search(r"SectionProfile: name=(.*?) timer_labels=([01])(?: guarded_copy=([01]) direct_copy=([01]))?$", row["event"])
        if match:
            copy_states.append((match[1], int(match[3]), int(match[4])) if match[3] else None)
            state = (match[1], int(match[2]))
            if not states or states[-1] != state:
                states.append(state)
        elif "SectionProfile:" in row["event"]:
            malformed.append(row["event"])
    expected = [("", 0), ("Section_Urban", 1), ("", 0), ("Section_Wall", 0)]
    passed = states == expected
    if section is not None:
        manifest = json.loads((folder / "manifest.json").read_bytes())
        overrides = manifest.get("overrides", {})
        selected = overrides.get("KZSF_TIMER_LABEL_LEVEL", "").split(",")
        guarded = overrides.get("GOW3_GUARDED_COPY_LEVEL", "").split(",")
        expected = [("", 0), (section, int(section in selected or section in guarded))]
        passed = (manifest.get("status") == "captured"
                  and "GOW3_DISJOINT_TIMER_LABEL_WRITE" not in overrides
                  and states == expected)
    copy_verified = None
    if any(state is not None for state in copy_states):
        manifest = json.loads((folder / "manifest.json").read_bytes())
        overrides = manifest.get("overrides", {})
        guarded = set(filter(None, overrides.get("GOW3_GUARDED_COPY_LEVEL", "").split(",")))
        if "GOW3_DISJOINT_TIMER_LABEL_WRITE" in overrides:
            guarded.clear()
        direct = guarded.intersection(overrides.get("GOW3_DIRECT_COPY_LEVEL", "").split(","))
        copy_verified = all(state is not None and state[1:] == (state[0] in guarded, state[0] in direct)
                            for state in copy_states)
    result = dict(expected=expected, observed=states, copy_verified=copy_verified,
                  malformed_events=malformed, passed=passed and copy_verified is not False and not malformed)
    (folder / "section-transition-review.json").write_text(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--section", help="Expected active section for a single checkpoint")
    args = parser.parse_args()
    result = review(args.run, args.section)
    print(json.dumps(result))
    raise SystemExit(0 if result["passed"] else 1)
