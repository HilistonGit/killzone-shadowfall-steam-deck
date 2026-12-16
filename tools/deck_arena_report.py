"""Join sparse backing and arena size by report. Missing top-list entries are unknown."""
import re


def arena_rows(rows):
    reports = []
    current = None
    for stamp, line in rows:
        if line.startswith("VRAM: device usage"):
            m = re.search(r'device usage (\d+) MiB; (\d+) images (\d+) MiB; buffer arena (\d+) MiB', line)
            if not m:
                raise ValueError('Unrecognized arena report')
            device, count, images, arena = map(int, m.groups())
            current = dict(last_flip_s=stamp, device_mib=device, images=count,
                           image_mib=images, arena_mib=arena, stream_copy_kib=None)
            reports.append(current)
        elif line.startswith("VRAM: read-only sparse backing by shader:"):
            if not current or current['last_flip_s'] != stamp:
                continue
            hits = re.findall(r'\bd1c4ffa0877dbef0:(\d+) KiB', line)
            if hits:
                if len(hits) != 1 or current['stream_copy_kib'] is not None:
                    raise ValueError('Duplicate stream copy row')
                current['stream_copy_kib'] = int(hits[0])
    return reports

