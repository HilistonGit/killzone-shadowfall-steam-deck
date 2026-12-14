"""Audit Vulkan timestamp coverage against the benchmark's monotonic recording window."""
import argparse
from collections import defaultdict
import json
import re
from pathlib import Path

from deck_pacing_report import read_frames

FRAME = re.compile(r"GPU frame seq=(\d+) display_cpu_us=(\d+) marked_span_ms=([\d.]+) segments=(\d+) query_slice_full=(\d+)")

FRAME_PASS = re.compile(r"^GPU frame pass seq=(\d+) key=([a-f0-9]+) marked_ms=([\d.]+) segments=(\d+) label=(.*)$")


def coverage(folder, window=None):
    manifest = json.loads((folder / "manifest.json").read_text())
    metrics = json.loads((folder / "metrics.json").read_text())
    start = manifest["logging_request_monotonic_s"]
    duration = metrics["duration_s"]
    lower, upper = window if window is not None else (0, duration)
    if not 0 <= lower < upper <= duration:
        raise ValueError("GPU analysis window must fit within the capture")
    samples = []
    passes = defaultdict(list)
    with (folder / "capture-game.log").open(errors="replace") as log:
        for line in log:
            match = FRAME.search(line)
            if match:
                seq, stamp, span, segments, full = match.groups()
                elapsed = int(stamp) / 1e6 - start
                if lower <= elapsed <= upper:
                    samples.append((int(seq), elapsed, float(span), int(segments), int(full)))
            detail = FRAME_PASS.match(line)
            if detail:
                seq, key, span, segments, label = detail.groups()
                passes[int(seq)].append(dict(key=key, marked_ms=float(span),
                                             segments=int(segments), label=label))
    result = dict(recording_seconds=duration, present_samples=metrics["frames"],
                  vulkan_samples=len(samples), anchor="logging request (approximate)")
    if window is not None:
        result["analysis_window_s"] = list(window)
        result["window_present_samples"] = sum(
            lower <= elapsed <= upper for elapsed, _ in read_frames(folder / "frames.csv")
        )
    if samples:
        deltas = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
        peak = max(samples, key=lambda s: s[2])
        result.update(first_sample_s=samples[0][1], tail_without_sample_s=upper-samples[-1][1],
                      missing_sequence_ids=sum(max(0, d-1) for d in deltas),
                      nonincreasing_sequence_steps=sum(d <= 0 for d in deltas),
                      saturated_frames=sum(s[4] for s in samples),
                      largest_marked_span_ms=peak[2], largest_span_elapsed_s=peak[1])
        if passes:
            in_window = {sample[0] for sample in samples}
            detailed = in_window & passes.keys()
            result.update(frames_with_pass_breakdown=len(detailed),
                          largest_span_passes=passes.get(peak[0], []))
            summaries = defaultdict(lambda: [0.0, 0])
            for seq in sorted(detailed):
                for detail in passes[seq]:
                    key = (detail["key"], detail["label"])
                    summaries[key][0] += detail["marked_ms"]
                    summaries[key][1] += detail["segments"]
            result["largest_pass_totals"] = [
                dict(key=key, label=label, marked_ms_sum=round(total, 3), segments=segments)
                for (key, label), (total, segments) in
                sorted(summaries.items(), key=lambda item: (-item[1][0], item[0]))[:10]
            ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--window", nargs=2, type=float, metavar=("START_S", "END_S"))
    args = parser.parse_args()
    print(json.dumps(coverage(args.run, args.window), indent=2))
