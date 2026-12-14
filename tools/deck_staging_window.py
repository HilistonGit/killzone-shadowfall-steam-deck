"""Review staging pool experiments on the Sewers checkpoint and matching routes."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

from benchmark import summarize
from deck_pacing_report import read_frames
from deck_restored_camera_rank import restored_window


def review(run, start, end):
    manifest = json.loads((run / "manifest.json").read_bytes())
    if manifest.get("status") != "captured" or not manifest.get("flight_verified"):
        return {"run": run.name, "status": "unverified"}
    frames = read_frames(run / "frames.csv")
    window = [(t, ms) for t, ms in frames if start <= t - ms / 1000 and t <= end]
    if not window:
        raise ValueError(f"No full frames in window for {run.name}")
    peak_t, peak_ms = max(window, key=lambda frame: frame[1])
    outside = [ms for t, ms in frames if t < start or t - ms / 1000 >= end]
    log = (run / "capture-game.log").read_text(errors="replace")
    allocations = Counter((kind, int(size)) for kind, size in re.findall(
        r"Streaming large staging: type (\d+) request \d+ allocate (\d+) bytes", log))
    telemetry = json.loads((run / "telemetry.json").read_bytes())
    return dict(run=run.name, section=manifest.get("start_section"),
                layout=manifest["overrides"].get("GOW3_STAGING_RESERVE_LAYOUT"),
                window_frames=len(window), peak_s=peak_t, peak_ms=peak_ms,
                window_p99_ms=summarize([ms for _, ms in window])["p99_ms"],
                outside_peak_ms=max(outside, default=None),
                over100=sum(ms > 100 for _, ms in frames),
                dedicated_allocations_capture=[dict(type=k, bytes=n, count=v)
                    for (k, n), v in sorted(allocations.items())],
                max_swap_mib=max(r["VmSwap_mib"] for r in telemetry),
                native_window=restored_window(run, 0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--window", type=float, nargs=2, default=(16, 20))
    args = parser.parse_args()
    if not 0 <= args.window[0] < args.window[1]:
        parser.error("Window bounds must be ordered and nonnegative")
    print(json.dumps([review(run, *args.window) for run in args.runs], indent=2))
