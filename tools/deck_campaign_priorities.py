"""Rank candidate gameplay hitches in a collected campaign suite."""
import argparse
from collections import Counter
import csv
import json
import math
import re
from statistics import median
from pathlib import Path

from deck_campaign_scenario import MISSION_CARD_COUNTS


def nearby_port_peaks(lines, end_s, duration_ms, time_tolerance_ms=20):
    candidates = []
    for line in lines:
        if not line.startswith("Window peak: "):
            continue
        try:
            data = dict(pair.split("=", 1) for pair in line.split()[2:])
            delta_ms = (int(data["end_us"]) / 1e6 - end_s) * 1000
            values = {k: float(v) for k, v in data.items() if k != "end_us"}
            duration_delta = values["frame_ms"] - duration_ms
        except (ValueError, KeyError):
            continue
        # Preserve ambiguity and both residuals across the independent frame boundaries.
        if abs(delta_ms) <= time_tolerance_ms and abs(duration_delta) <= 3 and all(map(math.isfinite, values.values())):
            candidates.append(dict(end_us=int(data["end_us"]), end_delta_ms=round(delta_ms, 3),
                                   duration_delta_ms=round(duration_delta, 3), counters=values))
    return candidates


def estimate_port_clock_offset(lines, frames, flight_start, excluded_end=None):
    anchors = []
    matched_ends = set()
    for line in lines:
        match = re.match(r"^Window peak: end_us=(\d+) frame_ms=([\d.]+)", line)
        if match is None:
            continue
        native_end, duration = int(match[1]) / 1e6, float(match[2])
        if duration < 45:
            continue
        candidates = [flight_start + end for ms, end in frames
                      if abs(ms - duration) <= 1 and abs(flight_start + end - native_end) <= .18]
        if len(candidates) != 1:
            continue
        end, = candidates
        if end != excluded_end and end not in matched_ends:
            anchors.append(native_end - end)
            matched_ends.add(end)
    if len(anchors) < 3:
        return None
    offset = median(anchors)
    if max(abs(anchor - offset) for anchor in anchors) > .002:
        return None
    return offset, len(anchors)


def thread_wait_overlap(path, begin_s, end_s):
    """Summarize samples inside the estimated frame interval on the host clock."""
    with path.open() as stream:
        samples = [row for row in csv.DictReader(stream)
                   if begin_s <= float(row["monotonic_s"]) <= end_s]
    if len(samples) < 2:
        return None
    first, last = samples[0], samples[-1]
    cpu_ns = int(last["cpu_ns"]) - int(first["cpu_ns"])
    ready_ns = int(last["ready_ns"]) - int(first["ready_ns"])
    if min(cpu_ns, ready_ns) < 0:
        raise ValueError("Thread scheduler counters decreased")
    return dict(samples=len(samples),
                sampled_span_ms=round((float(last["monotonic_s"]) -
                                       float(first["monotonic_s"])) * 1000, 3),
                cpu_ms=round(cpu_ns / 1e6, 3), runnable_wait_ms=round(ready_ns / 1e6, 3),
                states=dict(Counter(row["state"] for row in samples)),
                channels=dict(Counter(row["wchan"] for row in samples
                                      if row["wchan"] not in ("", "0"))))


def nearby_screenshots(events, begin_s, end_s):
    """Report timing proximity without attributing a hitch to screenshot capture."""
    candidates = []
    for event in events:
        if event.get("action") != "screenshot":
            continue
        start = event.get("begin_monotonic_ns")
        stop = event.get("end_monotonic_ns")
        if not isinstance(start, int) or not isinstance(stop, int) or stop < start:
            continue
        start_s, stop_s = start / 1e9, stop / 1e9
        if stop_s < begin_s - 0.5 or start_s > end_s + 0.5:
            continue
        candidates.append(dict(index=event.get("index"),
                               screenshot_start_after_frame_start_ms=round((start_s - begin_s) * 1000, 3),
                               screenshot_end_after_frame_start_ms=round((stop_s - begin_s) * 1000, 3),
                               overlap_ms=round(max(0, min(end_s, stop_s) - max(begin_s, start_s)) * 1000, 3)))
    return candidates


def verified_native_input_route(folder, route):
    if not isinstance(route.get("requested_chapter"), int) or not isinstance(route.get("requested_checkpoint"), int):
        return False
    review = folder / "route-visual-review.json"
    if not review.is_file():
        return False
    evidence = json.loads(review.read_text(encoding="utf-8"))
    if evidence.get("route_type") != "native_input" or evidence.get("proves_gameplay_coverage") is not True:
        return False
    capture = route.get("capture", [])
    planned = [(step["at_s"], step.get("input", "")) for step in sorted(capture, key=lambda step: step["at_s"])]
    events = json.loads((folder / "events.json").read_text())
    sent = [(event["scheduled_s"], event["input"]) for event in events if event.get("action") == "input"]
    return bool(planned) and planned == sent


def timed_compile_stages(lines, frame_end_us, frame_ms):
    pattern = re.compile(r"^\[compile-stage\] kind=(\S+) key=([0-9a-f]+) stage=(\S+) ms=([\d.]+) end_us=(\d+)$")
    frame_start_us = frame_end_us - frame_ms * 1000
    for line in lines:
        match = pattern.match(line.strip())
        if match is None:
            continue
        kind, key, stage, duration_ms, end_us = match.groups()
        duration_ms, end_us = float(duration_ms), int(end_us)
        if end_us > frame_start_us and end_us - duration_ms * 1000 < frame_end_us:
            yield dict(kind=kind, key=key, stage=stage, duration_ms=duration_ms, end_us=end_us)


def inspect_run(folder, manifest=None):
    if manifest is None:
        manifest = json.loads((folder / "manifest.json").read_text())
    if manifest.get("status") != "captured":
        raise ValueError(manifest.get("error") or f"run status: {manifest.get('status')}")
    if manifest.get("renderdoc_scope") in ("full_route", "single_frame"):
        raise ValueError("Frame-paced RenderDoc capture; use a matched realtime timing pass for ranking")
    if manifest.get("profile") == "syscall-stacks":
        raise ValueError("Ptrace stack capture can perturb frame timing; use a matching Tracy or timing pass")
    route = manifest["route"]
    is_flight = manifest.get("flight_verified")
    if not is_flight and not verified_native_input_route(folder, route):
        raise ValueError("missing verified flight or native input route")
    assets = set(manifest.get("level_asset_identity") or [])
    if not assets or not assets <= set(route.get("expected_asset_levels", [])):
        raise ValueError("chapter assets unconfirmed")
    frame_clock_start = float(manifest["logging_request_monotonic_s"])
    flight_start = frame_clock_start
    intervals = []
    if is_flight:
        legs = manifest["overrides"]["GOW3_BENCH_FLIGHT"].split(";")
        spans = [tuple(map(float, leg.split(",")[:2])) for leg in legs]
        for start, length in sorted(spans):
            if intervals and start <= intervals[-1][1]:
                intervals[-1] = (intervals[-1][0], max(intervals[-1][1], start + length))
            else:
                intervals.append((start, start + length))
        flight_start = float((folder / "flight.start").read_text())
    else:
        evidence = json.loads((folder / "route-visual-review.json").read_text(encoding="utf-8"))
        start = evidence.get("gameplay_capture_start_s", 0)
        duration = float(manifest["duration_s"])
        if type(start) not in (int, float) or not 0 <= start < duration:
            raise ValueError("invalid verified gameplay start")
        intervals.append((start, duration))
    offset = flight_start - frame_clock_start
    frames = []
    all_frames = []
    with (folder / "frames.csv").open() as stream:
        for line in stream:
            if line.startswith("fps,frametime,"):
                break
        else:
            raise ValueError("missing frame CSV header")
        for row in csv.DictReader(stream, fieldnames=line.strip().split(",")):
            seconds = float(row["elapsed"]) / 1e9 - offset
            ms = float(row["frametime"])
            if not math.isfinite(ms) or ms <= 0:
                continue
            all_frames.append((ms, seconds))
            if any(start <= seconds - ms/1000 and seconds < end for start, end in intervals):
                frames.append((ms, seconds))
    if not frames:
        raise ValueError("no active route frames")
    frames.sort()
    peak, when = frames[-1]
    target_ms = 1000 / 30
    captured_ms = math.fsum(ms for ms, _ in frames)
    excess_ms = math.fsum(max(ms - target_ms, 0) for ms, _ in frames)
    result = dict(peak_ms=peak, flight_s=round(when, 3), tier=1 if peak >= 100 else 2 if peak >= 50 else 3 if peak > 1000/30 else 4,
                p50_ms=round(median(ms for ms, _ in frames), 4),
                median_fps=round(median(1000 / ms for ms, _ in frames), 2),
                p95_ms=frames[math.ceil(len(frames)*.95)-1][0], p99_ms=frames[math.ceil(len(frames)*.99)-1][0],
                frames=len(frames), above50=sum(v>50 for v,t in frames), above100=sum(v>100 for v,t in frames),
                captured_frame_time_s=round(captured_ms / 1000, 3),
                excess_over_30fps_budget_ms=round(excess_ms, 2),
                excess_over_30fps_budget_ms_per_s=round(excess_ms / (captured_ms / 1000), 2),
                cache=manifest.get("cache_state"), build=manifest.get("build_sha256"),
                origin_checked=bool(route.get("expected_camera_origin")), visual_review_required=True)
    # MangoHud elapsed time is the point to replay. Flight time excludes the
    # launcher's recording lead-in and cannot be used as a capture trigger.
    result["route_type"] = "camera_flight" if is_flight else "native_input"
    result["peak_capture_elapsed_s"] = round(when + offset, 3)
    if "tracy_window" in manifest:
        window = result["tracy_window"] = manifest["tracy_window"]
        frame_end = when + offset
        result["peak_inside_planned_tracy_window"] = (
            window["start_s"] <= frame_end - peak / 1000
            and frame_end < window["start_s"] + window["seconds"]
        )
        result["tracy_trace_present"] = (folder / "trace.tracy").is_file()
    camera_start = restored = None
    camera_log = folder / "capture-errors.log"
    if is_flight and camera_log.is_file():
        camera_text = camera_log.read_text(encoding="utf-8", errors="replace")
        origins = re.findall(r"^BenchFlight capture origin ts_us=(\d+)$", camera_text, re.M)
        starts = re.findall(r"^BenchFlight started elapsed=([0-9]+\.[0-9]+) ", camera_text, re.M)
        if len(origins) == len(starts) == 1:
            first_update = int(origins[0]) / 1e6 + float(starts[0])
            camera_start = first_update - flight_start
            delta_ms = (when - camera_start) * 1000
            result["peak_end_after_camera_start_ms"] = round(delta_ms, 2)
            result["peak_overlaps_camera_start"] = 0 <= delta_ms <= peak
        finishes = re.findall(
            r"^BenchFlight finished elapsed=([0-9]+\.[0-9]+); native camera restored$",
            camera_text, re.M)
        if len(origins) == len(finishes) == 1:
            restored = int(origins[0]) / 1e6 + float(finishes[0]) - flight_start
            post = sorted((ms, seconds) for ms, seconds in all_frames
                          if seconds - ms / 1000 >= restored)
            time_ms = math.fsum(ms for ms, _ in post)
            if time_ms >= 1000:
                worst_ms, worst_s = post[-1]
                result["post_flight_native_view"] = dict(
                    restored_capture_s=round(restored + offset, 3),
                    frame_time_s=round(time_ms / 1000, 3),
                    frames=len(post),
                    average_fps=round(1000 * len(post) / time_ms, 2),
                    p50_ms=round(median(ms for ms, _ in post), 4),
                    median_fps=round(median(1000 / ms for ms, _ in post), 2),
                    p99_ms=post[math.ceil(len(post) * .99) - 1][0],
                    peak_ms=worst_ms,
                    peak_capture_elapsed_s=round(worst_s + offset, 3),
                    above40=sum(ms > 40 for ms, _ in post))
                settled = [(ms, end) for ms, end in post if end - ms / 1000 >= restored + 4]
                measured_ms = math.fsum(ms for ms, _ in settled)
                if measured_ms >= 1000:
                    result["settled_native_view"] = dict(
                        start_capture_s=round(restored + offset + 4, 3),
                        frame_time_s=round(measured_ms / 1000, 3), frames=len(settled),
                        p50_ms=round(median(ms for ms, _ in settled), 4),
                        median_fps=round(median(1000 / ms for ms, _ in settled), 2),
                        p99_ms=settled[math.ceil(len(settled) * .99) - 1][0],
                        peak_ms=settled[-1][0])
                telemetry = folder / "telemetry.json"
                if telemetry.is_file():
                    try:
                        samples = [sample for sample in json.loads(telemetry.read_text())
                                   if flight_start + restored <= sample["monotonic_ns"] / 1e9
                                   <= flight_start + max(seconds for _, seconds in post)]
                        if samples:
                            medians = {}
                            for key in ("gpu_busy_pct", "gpu_clock_mhz", "apu_power_w", "gpu_temp_c"):
                                values = [sample[key] for sample in samples if isinstance(sample.get(key), (int, float))]
                                if values:
                                    medians[key] = round(median(values), 2)
                            result["post_flight_native_view"]["telemetry"] = dict(
                                samples=len(samples), median=medians)
                    except (OSError, ValueError, KeyError, TypeError) as error:
                        result["post_flight_native_view"]["telemetry_error"] = str(error)
    events = folder / "events.json"
    if events.is_file():
        try:
            end_s = flight_start + when
            result["peak_nearby_screenshots"] = nearby_screenshots(
                json.loads(events.read_text()), end_s - peak / 1000, end_s)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            result["peak_screenshot_timing_error"] = str(error)
    for thread in ("main", "gpu"):
        trace = folder / f"{thread}-wait.csv"
        if trace.is_file():
            end_s = flight_start + when
            try:
                result[f"peak_{thread}_thread_samples"] = thread_wait_overlap(trace, end_s - peak / 1000, end_s)
            except (OSError, ValueError, TypeError, KeyError) as error:
                result[f"peak_{thread}_thread_sampling_error"] = str(error)
    clock_offset = 0.0
    log = folder / "capture-game.log"
    lines = []
    if log.is_file():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        end_s = flight_start + when
        calibration = estimate_port_clock_offset(lines, all_frames, flight_start, excluded_end=end_s)
        if calibration is None:
            candidates = nearby_port_peaks(lines, end_s, peak)
        else:
            clock_offset, anchors = calibration
            candidates = nearby_port_peaks(lines, end_s + clock_offset, peak, time_tolerance_ms=2)
            result["port_clock_calibration"] = dict(offset_ms=round(clock_offset * 1000, 3),
                                                    anchors=anchors)
        if candidates:
            result["port_peak_candidates"] = candidates
        stages = folder / "capture-compile-stages.log"
        if len(candidates) == 1 and stages.is_file():
            peak = candidates[0]
            with stages.open(encoding="utf-8", errors="replace") as stage_lines:
                compiled = list(timed_compile_stages(stage_lines, peak["end_us"], peak["counters"]["frame_ms"]))
            if compiled:
                result["port_peak_compile_stages"] = compiled
    for event, boundary in (("start", camera_start), ("restore", restored)):
        if boundary is None:
            continue
        transition = [(ms, seconds) for ms, seconds in all_frames
                      if seconds + clock_offset - ms / 1000 <= boundary < seconds + clock_offset]
        if transition:
            ms, seconds = max(transition)
            transition_end = flight_start + seconds + clock_offset
            native = nearby_port_peaks(lines, transition_end, ms,
                                       time_tolerance_ms=2 if "port_clock_calibration" in result else 20)
            result[f"camera_{event}_transition"] = dict(
                frame_ms=ms, capture_elapsed_s=round(seconds + offset, 3),
                clock_calibrated="port_clock_calibration" in result,
                native_peak_candidates=native)
            result[f"camera_{event}_transition"][f"end_after_{event}_ms"] = round(
                (seconds + clock_offset - boundary) * 1000, 3)
    return result


def capture_evidence_rank(folder, build):
    if not (folder / "manifest.json").is_file():
        return 0
    try:
        manifest = json.loads((folder / "manifest.json").read_text())
        if (manifest.get("status") == "captured"
                and manifest.get("build_sha256") == build):
            inspect_run(folder, manifest)
            return 2
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return 1


def report(suite, resumed=(), output=None):
    rows, gaps, pending, outside, non_gameplay = [], [], [], [], []
    routes = {}
    for source in (suite, *resumed):
        for spec in json.loads((source / "plan.json").read_text())["runs"]:
            name = spec["name"]
            route_id = re.sub(r"^\d{8}-\d{6}-", "", name)
            key = (route_id, spec.get("build"))
            folder = source / name
            current = routes.get(key)
            if (current is None or capture_evidence_rank(folder, key[1])
                    >= capture_evidence_rank(current, key[1])):
                routes[key] = folder

    for (_, build), folder in routes.items():
        name = folder.name
        if not (folder / "manifest.json").is_file():
            pending.append(name)
            continue
        entry = dict(run=name)
        if resumed:
            entry["suite"] = str(folder.parent.resolve())
        try:
            manifest = json.loads((folder / "manifest.json").read_text())
            if resumed and manifest.get("status") == "captured" and manifest.get("build_sha256") != build:
                raise ValueError("capture does not match the planned build")
            route = manifest.get("route", {})
            chapter = route.get("requested_chapter")
            checkpoint = route.get("requested_checkpoint")
            count = MISSION_CARD_COUNTS.get(chapter)
            if count and isinstance(checkpoint, int) and checkpoint > count:
                entry["outside_known_mission_cards"] = True
                entry["requested_checkpoint"] = checkpoint
                entry["mission_cards"] = count
                outside.append(entry)
                continue
            measured = dict(**entry, **inspect_run(folder, manifest))
            review_path = folder / "route-visual-review.json"
            if review_path.is_file():
                try:
                    measured["route_visual_review"] = json.loads(review_path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as error:
                    measured["visual_review_error"] = str(error)
            visual = measured.get("route_visual_review")
            target_rows = (non_gameplay if isinstance(visual, dict)
                           and visual.get("proves_gameplay_coverage") is False else rows)
            target_rows.append(measured)
        except (OSError, ValueError, KeyError, TypeError) as error:
            gaps.append(dict(**entry, reason=str(error)))
    rows.sort(key=lambda r: (r["tier"], -r["peak_ms"], -r["above50"]))
    steady = []
    for row in rows:
        phase = "native_input" if row["route_type"] == "native_input" else "post_flight_native_view"
        view = row if phase == "native_input" else row.get(phase)
        if view:
            steady.append(dict(run=row["run"], phase=phase, frames=view["frames"],
                               p50_ms=view["p50_ms"], median_fps=view["median_fps"],
                               p99_ms=view["p99_ms"], peak_ms=view["peak_ms"]))
    steady.sort(key=lambda row: (row["median_fps"], -row["p99_ms"], row["run"]))
    settled_views = sorted(
        (dict(run=row["run"], **row["settled_native_view"]) for row in rows
         if "settled_native_view" in row),
        key=lambda view: (view["median_fps"], -view["p99_ms"], view["run"]))
    camera_transitions = []
    for row in (*rows, *non_gameplay):
        for event in ("start", "restore"):
            transition = row.get(f"camera_{event}_transition")
            if transition:
                camera_transitions.append(dict(run=row["run"], event=event, **transition))
    camera_transitions.sort(key=lambda row: (-row["frame_ms"], row["run"], row["event"]))
    target = output or suite / "campaign-priorities.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(candidates=rows, steady_gameplay_candidates=steady,
                                    settled_native_views=settled_views,
                                    camera_transitions=camera_transitions,
                                    non_gameplay_routes=non_gameplay, coverage_gaps=gaps,
                                    awaiting_manifest=pending, outside_known_cards=outside), indent=2))
    temp.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("--resume", action="append", default=[], type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.resume and args.output is None:
        parser.error("--resume requires a separate --output")
    report(args.suite, args.resume, args.output)
