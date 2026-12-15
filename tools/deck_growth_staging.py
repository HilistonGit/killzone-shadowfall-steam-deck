"""Audit Growth Chamber staging reserves without merging loading and traversal."""
import json
import re
from pathlib import Path
from deck_growth_compare import check
from deck_grounded_campaign import growth_reserve
from deck_grounded_report import screen
from deck_patriot_transition import peak_faults


def review(folders):
    reference = None
    for folder in folders:
        conditions, result = check(folder, 1)
        if result['compile_ms']:
            raise ValueError(f'Compilation during route: {folder}')
        layout = 'GOW3_STAGING_RESERVE_LAYOUT'
        actual = conditions['overrides'].pop(layout, None)
        _, plan = growth_reserve('audit', 'build', result['point'], 'seed', reserve=True)
        if actual is not None and actual != plan['env'][layout]:
            raise ValueError('Unexpected layout')
        if reference is None:
            reference = conditions
        if reference != conditions:
            raise ValueError([k for k in reference if reference[k] != conditions[k]])
        report = screen(folder)
        samples = json.loads((folder / 'telemetry.json').read_text())
        peak = report['windows'][0]
        faults = peak_faults(samples, peak['at_s'], peak['max_ms'])
        movement = report['windows'][3]
        log = (folder / 'capture-game.log').read_text(errors='replace')
        if actual and f'GPU: unified staging reserve 480 MiB; layout {actual}' not in log:
            # Startup messages may only be available in the full runtime log.
            print('Verify reserve in full startup log:', folder.name)
        print(folder.name, 'B' if actual else 'A', 'load', peak['max_ms'],
              'major', faults['major'], 'swap', result['swap_mib'],
              '30-40s', movement['max_ms'], 'at', movement['at_s'],
              'over100 after 10s', sum(w['over100'] for w in report['windows'][1:]),
              'peak alloc', max(map(float, re.findall(
                   r'nested staging allocation ([0-9.]+) ms', log)), default=None))


if __name__ == '__main__':
    import sys
    review(map(Path, sys.argv[1:]))
