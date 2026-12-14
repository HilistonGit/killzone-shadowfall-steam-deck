"""Read command counts from a verified RDC without creating a replay device."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess


def offline_review(folder, converter):
    records = json.loads((folder / "renderdoc-captures.json").read_text())
    record, = records
    capture = folder / Path(record["file"]).name
    if capture.stat().st_size != record["bytes"]:
        raise ValueError("RenderDoc capture size differs from the device record")
    with capture.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != record["sha256"]:
            raise ValueError("RenderDoc capture hash differs from the device record")

    timeline = folder / "renderdoc-command-timeline.json"
    if not timeline.is_file():
        staging = timeline.with_suffix(".part.json")
        subprocess.run([str(converter), "convert", "--filename", str(capture),
                        "--output", str(staging), "--convert-format", "chrome.json"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       check=True, timeout=150)
        staging.replace(timeline)

    events = json.loads(timeline.read_text())["traceEvents"]
    counts = Counter(event["name"] for event in events
                     if event.get("cat") == "Frame Capture" and event["ph"] in ("B", "i")
                     and event.get("name", "").startswith("vkCmd"))
    if not counts:
        raise ValueError("RenderDoc timeline contains no Vulkan commands")
    timing_path = folder / "events.json"
    events = json.loads(timing_path.read_text()) if timing_path.is_file() else []
    result = {
        "trigger": next((event for event in events if event["action"] == "slow_window_observed"), None),
        "request": next((event for event in events if event["action"] == "renderdoc_frame"), None),
        "reported_capture": records,
        "command_counts": dict(sorted(counts.items())),
        "draw_commands": sum(n for name, n in counts.items() if name.startswith("vkCmdDraw")),
        "copy_commands": sum(n for name, n in counts.items() if name.startswith("vkCmdCopy")),
        "barrier_commands": sum(n for name, n in counts.items() if name.startswith("vkCmdPipelineBarrier")),
        "scope": "Offline inventory of recorded Vulkan commands, without GPU execution timings.",
    }
    report = folder / "renderdoc-command-review.json"
    report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
