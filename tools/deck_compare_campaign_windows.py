"""Compare completed native-camera windows in two campaign sweeps."""
import argparse
import json
import math
import re
from pathlib import Path

from deck_restored_camera_rank import restored_window


def checkpoints(suite):
    results = {}
    for manifest in sorted(suite.glob("*/manifest.json")):
        data = json.loads(manifest.read_bytes())
        route = data.get("route", {})
        key = (route.get("requested_chapter"), route.get("requested_checkpoint"))
        if None in key:
            continue
        if key in results:
            raise ValueError(f"Multiple runs for checkpoint {key} in {suite}")
        results[key] = manifest.parent
    return results


def evidence(run, settle_seconds):
    window = restored_window(run, settle_seconds)
    if window is None:
        return None
    events = json.loads((run / "section-events.json").read_bytes())
    sections = [match[1] for event in events if event["phase"] == "setup"
                if (match := re.search(r"BenchSection:.* name=(\S+)", event["event"]))]
    matrix = json.loads((run / "camera.json").read_bytes())["inverse_view"]
    return window, sections[-1] if sections else None, [matrix[i] for i in (3, 7, 11)]


def compare(before, after, settle_seconds=2):
    previous = checkpoints(before)
    rows = []
    for key, run in checkpoints(after).items():
        row = {"checkpoint": "%02d-%02d" % key}
        rows.append(row)
        if key not in previous:
            row["status"] = "missing previous checkpoint"
            continue
        left, right = evidence(previous[key], settle_seconds), evidence(run, settle_seconds)
        if not left or not right:
            row["status"] = "missing verified native-camera window"
            continue
        row.update(settle_seconds=settle_seconds, start_s=[left[0]["start_s"], right[0]["start_s"]],
                   sections=[left[1], right[1]], camera_distance=math.dist(left[2], right[2]),
                   frames=[left[0]["frames"], right[0]["frames"]],
                   median_fps=[left[0]["median_fps"], right[0]["median_fps"]])
        for metric in ("p95_ms", "p99_ms", "over_50ms_count"):
            row[metric] = [left[0][metric], right[0][metric]]
        row["status"] = ("review camera and route" if left[1] and left[1] == right[1]
                         else "section missing or changed")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--settle-seconds", type=int, choices=(0, 2), default=2,
                        help="seconds to skip after restoring the native camera (default: 2)")
    args = parser.parse_args()
    print(json.dumps(compare(args.before, args.after, args.settle_seconds), indent=2))
