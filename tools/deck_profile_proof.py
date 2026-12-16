"""Verify runtime profile effects separately from timing comparisons."""
import json
from pathlib import Path
import re
import sys


def evidence(card, events, log):
    section, flags = {'04-02': ('Trains', '111'), '05-01': ('Section_Wall', '111'),
                      '07-04': ('Section_Maintenance', '000')}[card]
    seen = {''.join(m.groups()) for event in events if (m := re.fullmatch(
        rf'SectionProfile: name={section} timer_labels=(\d) guarded_copy=(\d) direct_copy=(\d)',
        event['event']))}
    if seen != {flags}:
        raise ValueError(f'{section}: missing or conflicting section flags')
    if card == '04-02':
        claims = re.findall(r'^Trains pair: claim type=([01]) frame=(\d+) size=67108864 remaining=0$', log, re.M)
        if (len(claims) != 2 or log.count('Trains pair: claim') != 2
                or len({t for t, _ in claims}) != 2 or claims[0][1] != claims[1][1]):
            raise ValueError('Missing paired Trains claims')
        return dict(section=section, pair_frame=int(claims[0][1]))
    if card == '05-01':
        ages = re.findall(r'^Staging descent: frame=(\d+) size32=\d size64=\d ring=\d+ age=(\d+)$', log, re.M)
        if ('Staging retain24:' not in log or any(
                {age for tick, age in ages if lo <= int(tick) <= hi} != {'2900'}
                for lo, hi in ((6000,6900),(7200,8100)))):
            raise ValueError('Wall retention not proven across streaming burst')
        return dict(section=section, idle_ticks=2900)
    if 'Staging retain24:' not in log or 'Maintenance borrow:' not in log:
        raise ValueError('Maintenance reuse not observed')
    return dict(section=section, borrows=log.count('Maintenance borrow:'))


def verify(folder, build):
    m = json.loads((folder/'manifest.json').read_bytes())
    route = m['route']
    card = f"{route['requested_chapter']:02d}-{route['requested_checkpoint']:02d}"
    env = m['overrides']
    if (m['status'] != 'captured' or m['build_sha256'] != build
            or sorted(m['level_asset_identity']) != sorted(route['expected_asset_levels'])
            or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
            or any(key.endswith('_LEVEL') or key == 'GOW3_DISJOINT_TIMER_LABEL_WRITE' for key in env)):
        raise ValueError('Wrong build, asset or profile override')
    return evidence(card, json.loads((folder/'section-events.json').read_bytes()),
                    (folder/'capture-game.log').read_text(errors='replace'))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit('Usage: deck_profile_proof.py SHA256 RUN [RUN ...]')
    for directory in sys.argv[2:]:
        print(directory, verify(Path(directory), sys.argv[1]))
