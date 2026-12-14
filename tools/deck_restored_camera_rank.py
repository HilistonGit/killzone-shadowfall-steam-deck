"""Rank verified campaign checkpoints by frame time after native camera restoration."""
import argparse
import csv
import json
import re
import statistics
from pathlib import Path

from benchmark import summarize


def restored_window(run, settle_seconds=2):
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest.get("status") != "captured" or not manifest.get("flight_verified"):
        return None
    errors = (run / "capture-errors.log").read_text(errors="replace")
    restores = re.findall(r"BenchFlight finished elapsed=([\d.]+); native camera restored", errors)
    if len(restores) != 1:
        return None
    origins = re.findall(r"^BenchFlight capture origin ts_us=(\d+)$", errors, re.M)
    if len(origins) > 1:
        return None
    # Older recordings may only contain the host-issued flight start.
    origin = int(origins[0]) / 1e6 if origins else float((run / "flight.start").read_text())
    start = origin - manifest["logging_request_monotonic_s"] + float(restores[0]) + settle_seconds
    with (run / "frames.csv").open() as stream:
        header = next(line for line in stream if line.startswith("fps,frametime,"))
        rows = csv.DictReader(stream, fieldnames=header.strip().split(","))
        frames = [float(row["frametime"]) for row in rows if int(row["elapsed"]) / 1e9 - float(row["frametime"]) / 1000 >= start]
    if len(frames) < 60:
        return None
    metrics = summarize(frames)
    return {"p95_ms": metrics["p95_ms"], "p99_ms": metrics["p99_ms"],
            "over_50ms_count": metrics["over_50ms_count"], "run": run.name, "start_s": round(start, 3), "frames": len(frames),
            "median_fps": round(1000 / statistics.median(frames), 2)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path, nargs="+")
    args = parser.parse_args()
    results = []
    for suite in args.suite:
        for manifest_path in sorted(suite.glob("*/manifest.json")):
            result = restored_window(manifest_path.parent)
            if result:
                results.append(result)
    print(json.dumps(sorted(results, key=lambda item: item["median_fps"]), indent=2))
