"""Prepare short Tracy follow-ups for campaign spikes or low native-view frame rates."""
import argparse
import json
import math
from pathlib import Path


def followup_windows(rows, phase):
    if phase == "settled-view":
        eligible = [row for row in rows if "settled_native_view" in row]
        for row in sorted(eligible, key=lambda r: r["settled_native_view"]["median_fps"]):
            view = row["settled_native_view"]
            if view["median_fps"] <= 27:
                yield row, view["start_capture_s"]
        return
    if phase == "native-view":
        native = [(row, row["post_flight_native_view"]) for row in rows if "post_flight_native_view" in row]
        for row, view in sorted(native, key=lambda item: item[1]["average_fps"]):
            # Include a sustained loss of at least 10% from the native 30 FPS target.
            if view["average_fps"] <= 27 or view["above40"] * 2 >= view["frames"]:
                yield row, view["restored_capture_s"]
        return

    for row in sorted(rows, key=lambda r: (r["tier"], -r["peak_ms"])):
        trace_covers_peak = row.get("tracy_trace_present") and row.get("peak_inside_planned_tracy_window")
        if row["peak_ms"] >= 50 and not trace_covers_peak:
            yield row, row["peak_capture_elapsed_s"]


def prepare(suite, output, limit, phase="spike", report_path=None):
    report = json.loads((report_path or suite / "campaign-priorities.json").read_text())
    original = json.loads((suite / "plan.json").read_text())
    specs_by_suite = {suite: {run["name"]: run for run in original["runs"]}}
    runs = []
    for row, target in followup_windows(report["candidates"], phase):
        name = row["run"]
        origin = Path(row["suite"]) if "suite" in row else suite
        if origin not in specs_by_suite:
            source_plan = json.loads((origin / "plan.json").read_text())
            specs_by_suite[origin] = {run["name"]: run for run in source_plan["runs"]}
        run = dict(specs_by_suite[origin][name])
        manifest = json.loads((origin / name / "manifest.json").read_text())
        if manifest.get("status") != "captured" or run["build"] != manifest.get("build_sha256"):
            raise ValueError(f"Run does not match captured build: {name}")

        duration = run["seconds"]
        if not 0 <= target < duration:
            raise ValueError(f"Profile target lies outside route: {name}")
        if phase == "settled-view":
            # Preserve the original route and cover its settled tail, borrowing
            # preceding frames when fewer than five seconds remain.
            window = min(9, duration, max(5, math.ceil(duration - target)))
            if window < 5:
                continue
            start = min(math.floor(target), duration - window)
            suffix = "settled-view-tracy"
        elif phase == "native-view":
            window = min(9, math.ceil(duration - target))
            if window < 5:
                continue
            start = duration - window
            suffix = "native-view-tracy"
        else:
            window = 9
            # Keep roughly equal context around the slow frame.
            start = round(max(0, min(target - window / 2, duration - window)), 3)
            suffix = "focused-tracy"
        route = dict(manifest["route"])
        route["tracy_window"] = dict(start_s=start, seconds=window)
        route_name = f"{name}-{suffix}-route.json"
        (output.parent / route_name).write_text(json.dumps(route, indent=2) + "\n", encoding="utf-8")
        run.update(name=f"{name}-{suffix}", scenario=route_name, profile="tracy")
        runs.append(run)
        if len(runs) == limit:
            break

    if not runs:
        raise ValueError(f"No eligible campaign profiles for {phase}")
    original.update(runs=runs, require_multiple_levels=False)
    output.write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")
    return len(runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--phase", choices=("spike", "native-view", "settled-view"), default="spike")
    parser.add_argument("--report", type=Path, help="optional combined campaign priorities report")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    print(f"Prepared {prepare(args.suite, args.output, args.limit, args.phase, args.report)} automatic Tracy follow-ups")
