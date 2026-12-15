"""Audit one ordered Tower ABBA. Review screenshots separately before accepting changes."""
import hashlib
import json
from pathlib import Path
from deck_grounded_report import screen
from deck_patriot_transition import peak_faults
from deck_grounded_campaign import tower


def audit(folders):
    if len(folders) != 4:
        raise ValueError('Expected four captures in ABBA order')
    result = []
    previous = None
    for folder, variant in zip(folders, 'ABBA'):
        m = json.loads((folder / 'manifest.json').read_text())
        if m['route']['id'] != 'grounded-04-03' or m['level_asset_identity'] != ['terrorist_attack']:
            raise ValueError(f'Unexpected scene in {folder}')
        if previous is not None and m['started_utc'] <= previous:
            raise ValueError('Not in chronological order')
        previous = m['started_utc']
        if hashlib.sha256((folder / 'frames.csv').read_bytes()).hexdigest() != m['frames_sha256']:
            raise ValueError('Frame data changed')
        env = m['overrides']
        key = 'GOW3_STAGING_RESERVE_LAYOUT'
        _, plan = tower('reference', 'image', 'seed', reserve=variant == 'B')
        if env.pop(key, None) != plan['env'].get(key):
            raise ValueError('Unexpected allocation layout')
        for k in ('started_utc', 'pid', 'frames_sha256', 'start_temperature_c',
                  'telemetry_origin_monotonic_s', 'logging_request_monotonic_s'):
            m.pop(k)
        if not result:
            reference = m
        if reference != m:
            raise ValueError([k for k in set(reference) | set(m) if reference.get(k) != m.get(k)])
        report = screen(folder)
        if set(report['sections']) != {'Tower'} or report['compile_waits_ms']:
            raise ValueError('Wrong section or compiler interference')
        w = report['windows'][0]
        samples = json.loads((folder / 'telemetry.json').read_text())
        faults = peak_faults(samples, w['at_s'], w['max_ms'])
        result.append(dict(run=folder.name, variant=variant, peak=w['max_ms'], at=w['at_s'],
                           major=faults['major'], swap=round(max(s['VmSwap_mib'] for s in samples)),
                           later_over100=sum(i['over100'] for i in report['windows'][1:])))
    return result


if __name__ == '__main__':
    import sys
    for row in audit(list(map(Path, sys.argv[1:]))):
        print(row)
