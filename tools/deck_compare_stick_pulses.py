"""Compare matched stick pulses in two completed deck_input_latency reports."""
import argparse
import json
import re
from pathlib import Path
from statistics import median


def compare(control, candidate):
    manifests = [json.loads((path / "manifest.json").read_text()) for path in (control, candidate)]
    for field in ("build_sha256", "resolution", "duration_s", "cache_state", "settings_sha256"):
        if manifests[0][field] != manifests[1][field]:
            raise ValueError(f"Different {field}")
    routes = [manifest["route"] for manifest in manifests]
    for field in ("requested_chapter", "requested_checkpoint", "capture"):
        if routes[0][field] != routes[1][field]:
            raise ValueError(f"Different route field {field}")
    for folder, manifest in zip((control, candidate), manifests):
        if observed := manifest['route'].get('expected_observed_section'):
            from deck_grounded_report import require_observed_section
            require_observed_section(folder, observed)
        expected = manifest["route"].get("expected_start_section")
        if manifest["status"] != "captured" or (expected and manifest.get("start_section", {}).get("observed") != expected):
            raise ValueError("Incomplete run or incorrect section")
    commands = [int(event["input"][3:]) for event in routes[0]["capture"] if event.get("input") in ("rx=255", "rx=0")]
    pulses = [json.loads((path / "input-camera-latency-review.json").read_text())["pulses"] for path in (control, candidate)]
    if not commands or any([pulse["rx"] for pulse in run] != commands for run in pulses):
        raise ValueError("Recorded pulse sequence differs from the scheduled sequence")
    flights = [m.get("overrides", {}).get("GOW3_BENCH_FLIGHT") for m in manifests]
    if flights[0] != flights[1]:
        raise ValueError("Different camera flights")
    if flights[0]:
        first = min(event["at_s"] for event in routes[0]["capture"]
                    if event.get("input") in ("rx=255", "rx=0"))
        for path in (control, candidate):
            log = (path / "capture-errors.log").read_text(errors="replace")
            ends = re.findall(r"BenchFlight finished elapsed=([0-9.]+); native camera restored", log)
            if len(ends) != 1 or float(ends[0]) + 1 > first:
                raise ValueError("No settled native camera before stick probes")
    matched = [(a["camera_response_ms"], b["camera_response_ms"]) for a, b in zip(*pulses)
               if a.get("response_in_commanded_direction") and b.get("response_in_commanded_direction")]
    if not matched:
        raise ValueError("No paired directional responses")
    result = dict(control=control.name, candidate=candidate.name, scheduled=len(commands), paired=len(matched),
                control_camera_median_ms=median(a for a, b in matched),
                candidate_camera_median_ms=median(b for a, b in matched),
                paired_delta_median_ms=median(b - a for a, b in matched))
    # Keep unmatched presents out of both sides. Polling bounds are not photon times.
    linked = [(a, b) for a, b in zip(*pulses)
              if all(p.get("response_in_commanded_direction") and not p.get("rejected")
                     and "completion_after_ms" in p and "completion_observed_ms" in p
                     for p in (a, b))]
    result["paired_presents"] = len(linked)
    if linked:
        for key in ("completion_after_ms", "completion_observed_ms"):
            result[key] = dict(control=median(a[key] for a, b in linked),
                               candidate=median(b[key] for a, b in linked),
                               paired_delta=median(b[key] - a[key] for a, b in linked))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.control, args.candidate), indent=2))
