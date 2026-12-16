"""Trace grain inputs in native pass dumps. Addresses alone cannot prove channel writes."""
import re
from pathlib import Path
from collections import Counter
import sys


def trace(text):
    writers = {}
    for block in text.split('\n#'):
        head = block.split('\n', 1)[0].split()
        if not head or not head[0].isdigit():
            continue
        inputs = re.findall(r'^  samples (0x[0-9a-f]+) (\S+) (\d+x\d+)', block, re.M)
        if '00000000f6e9c7fe' in head:
            if len(inputs) < 8 or inputs[7][1:] != ('Bc1RgbaUnormBlock','128x128'):
                yield 'ambiguous inputs'
            else:
                producer, sources = writers.get(inputs[6][0], ('unknown', []))
                yield (producer, tuple(s[1:] for s in sources))
        for dst in re.findall(r'^  (?:writes\s+|color\d+ )(0x[0-9a-f]+) ', block, re.M):
            writers[dst] = (head[-1], inputs)


if __name__ == '__main__':
    counts = Counter()
    for path in Path(sys.argv[1]).glob('*/*/native-frame/frame_*.txt'):
        counts.update(trace(path.read_text(errors='replace')))
    print(counts)

