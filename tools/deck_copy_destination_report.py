"""Summarize destination-page conflicts and backing probes in a capture window."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path


def summarize(run, start, end):
    origin = json.loads((run / "manifest.json").read_text())["logging_request_monotonic_s"]
    probe = re.compile(r"CopyDestinationBacking src=(\w+) dst=(\w+) bytes=(\d+) unique=([01])")
    owner = re.compile(r"CopyOwnership us=(\d+) src=(\w+) dst=(\w+) bytes=(\d+) pages=[01],1 ranges=0,0 images=0,0")
    counts = Counter()
    sizes = Counter()
    pending = None
    with (run / "capture-errors.log").open(errors="replace") as log:
        for line in log:
            match = probe.search(line)
            if match:
                pending = match.groups()
                continue
            if "CopyOwnership us=" in line:
                match = owner.search(line)
                if match and start <= int(match[1]) / 1e6 - origin < end:
                    key = match.groups()[1:]
                    result = "unmeasured"
                    if pending and pending[:3] == key:
                        result = "unique" if pending[3] == "1" else "rejected"
                    counts[result] += 1
                    sizes[result] += int(match[4])
                pending = None
            elif "StreamDispatch start_us=" in line:
                pending = None
    return {key: {"copies": counts[key], "bytes": sizes[key]}
            for key in ("unique", "rejected", "unmeasured")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--start", type=float, default=4)
    parser.add_argument("--end", type=float, default=16)
    args = parser.parse_args()
    if not args.start < args.end:
        parser.error("expected start < end")
    print(json.dumps(summarize(args.run, args.start, args.end), indent=2))
