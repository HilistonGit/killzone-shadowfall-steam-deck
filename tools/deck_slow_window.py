"""Detect sustained slow frame windows, independently of single loading stalls."""
from collections import deque
import math

class SlowWindow:
    def __init__(self, start_s=0, window_s=2, threshold_ms=38, fraction=.7, max_frame_ms=150):
        values = (start_s, window_s, threshold_ms, fraction, max_frame_ms)
        if not all(math.isfinite(x) for x in values) or start_s < 0 or window_s <= 0 or not 0 < fraction <= 1 or not 0 < threshold_ms < max_frame_ms:
            raise ValueError('Invalid slow-window limits')
        self.start, self.window, self.threshold = start_s, window_s, threshold_ms
        self.fraction, self.maximum = fraction, max_frame_ms
        self.rows = deque()
        self.last = None
        self.trigger = None

    def feed(self, end_s, ms):
        if not math.isfinite(end_s) or not math.isfinite(ms) or ms <= 0:
            raise ValueError('Invalid frame sample')
        if self.last is not None and end_s <= self.last:
            raise ValueError('Frame timestamps must increase')
        gap = self.last is not None and end_s - self.last > self.maximum / 1000
        self.last = end_s
        if self.trigger:
            return None
        if end_s < self.start or ms > self.maximum or gap:
            self.rows.clear()
            return None
        self.rows.append((end_s, ms))
        while self.rows and self.rows[0][0] < end_s - self.window:
            self.rows.popleft()
        # Require near-full window coverage; a long single frame must not trigger.
        coverage = end_s - self.rows[0][0] + self.rows[0][1] / 1000
        if coverage < self.window or len(self.rows) < 10:
            return None
        slow = sum(v > self.threshold for _, v in self.rows)
        ratio = slow / len(self.rows)
        if ratio < self.fraction:
            return None
        self.trigger = dict(frame_elapsed_s=end_s, frames=len(self.rows),
            slow_fraction=ratio, mean_ms=sum(v for _, v in self.rows)/len(self.rows),
            threshold_ms=self.threshold, window_s=self.window,
            note='Sustained slow frames; gameplay classification must be independently verified.')
        return self.trigger


class LiveObserver:
    """Bounded incremental CSV observer. Never launches profilers or changes inputs."""
    def __init__(self, raw_dir, max_age_s=.5, **limits):
        from pathlib import Path
        self.directory = Path(raw_dir)
        self.detector = SlowWindow(**limits)
        self.max_age = max_age_s
        self.path = None
        self.offset = 0
        self.pending = b''
        self.header = None
        self.samples = self.stale = 0
        self.last_age = None

    def poll(self, capture_elapsed_s):
        import csv
        paths = [p for p in self.directory.glob('*.csv') if not p.name.endswith('_summary.csv')]
        if not paths:
            return None
        if len(paths) != 1 or (self.path is not None and self.path != paths[0]):
            raise ValueError('Ambiguous or replaced raw CSV')
        self.path = paths[0]
        if self.path.stat().st_size < self.offset:
            raise ValueError('Raw CSV was truncated')
        with self.path.open('rb') as source:
            source.seek(self.offset)
            chunk = source.read(65536)
        self.offset += len(chunk)
        lines = (self.pending + chunk).split(b'\n')
        self.pending = lines.pop()
        if len(self.pending) > 65536:
            raise ValueError('Oversized CSV row')
        event = None
        for line in lines:
            fields = next(csv.reader([line.decode('utf-8').rstrip('\r')]))
            if self.header is None:
                if 'frametime' in fields and 'elapsed' in fields:
                    self.header = fields
                continue
            if not fields:
                continue
            if len(fields) != len(self.header):
                raise ValueError('Malformed frame CSV row')
            row = dict(zip(self.header, fields))
            t, ms = float(row['elapsed']) / 1e9, float(row['frametime'])
            self.samples += 1
            self.last_age = capture_elapsed_s - t
            # Capture clocks start separately: reject uncertain or old data rather
            # than profiling a scene that may already have changed.
            if not math.isfinite(self.last_age) or not 0 <= self.last_age <= self.max_age:
                self.stale += 1
                self.detector.rows.clear()
                continue
            found = self.detector.feed(t, ms)
            if found:
                event = dict(found, observed_elapsed_s=capture_elapsed_s,
                             estimated_age_s=self.last_age)
        return event

    def summary(self):
        return dict(samples=self.samples, rejected_stale_samples=self.stale,
                    last_estimated_age_s=self.last_age,
                    trigger=self.detector.trigger, max_age_s=self.max_age,
                    clock_limit='Capture request and CSV clocks start separately; estimated age, not a synchronized clock measurement.')
