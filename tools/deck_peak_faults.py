"""Attribute major page faults around each campaign peak to sampled game threads."""
import argparse
import json
from collections import Counter
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def peak_faults(folder, elapsed):
    samples = read(folder / "telemetry.json")
    peak = read(folder / "manifest.json")["logging_request_monotonic_s"] + elapsed
    for before, after in zip(samples, samples[1:]):
        start = before["monotonic_ns"] / 1e9
        end = after["monotonic_ns"] / 1e9
        if start < peak <= end:
            previous = {t["tid"]: t for t in before["threads"]}
            by_name = Counter()
            for thread in after["threads"]:
                prior = previous.get(thread["tid"])
                if prior and prior["name"] == thread["name"]:
                    delta = thread["major_faults"] - prior["major_faults"]
                    if delta > 0:
                        by_name[thread["name"]] += delta
            return dict(interval_ms=round((end - start) * 1000, 1),
                        process_faults=after["process_major_faults"] - before["process_major_faults"],
                        thread_faults=dict(by_name.most_common()),
                        system_swapout_pages=after["vmstat"]["pswpout"] - before["vmstat"]["pswpout"])
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    for run in read(args.report)["candidates"]:
        print(json.dumps(dict(run=run["run"], frame_ms=run["peak_ms"],
                              interval=peak_faults(args.report.parent / run["run"],
                                                   run["peak_capture_elapsed_s"]))))
