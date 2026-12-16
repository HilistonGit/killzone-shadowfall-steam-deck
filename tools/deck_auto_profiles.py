"""Verify the three traced video flags on the Galileo automatic campaign build."""
import json
from pathlib import Path
import re
import sys

# Independent contract for the Galileo launch configuration as of cc6688b.
COPIES = {'Courtyard', 'Tower', 'Section_Growth_Chamber', 'Section_Wall',
          'Section_Landing', 'Section_Childhood'}
LABELS = {'Section_Base', 'Section_01', 'Section_Rooftops_2'}


def audit_events(events, *, epilogue=False):
    engine, profile = [], []
    offset = -1
    for hit in events:
        line = hit['event']
        if not line.startswith(('BenchSection:', 'SectionProfile:')):
            continue
        if (hit['source'] != 'errors.log' or hit['phase'] not in ('setup','capture')
                or hit['offset'] <= offset):
            raise ValueError('Unordered or untrusted section events')
        offset = hit['offset']
        if line.startswith('BenchSection:'):
            observed = re.fullmatch(r'BenchSection: object=([0-9a-f]+) accessor_image_offset=[0-9a-f]+ name=(\S*)', line)
            if not observed or bool(int(observed[1], 16)) != bool(observed[2]):
                raise ValueError('Missing live engine section')
            engine.append(observed[2])
        else:
            flags = re.fullmatch(r'SectionProfile: name=(\S*) timer_labels=([01]) guarded_copy=([01]) direct_copy=([01])', line)
            if not flags:
                raise ValueError('Incomplete profile event')
            name = flags[1]
            expected = '111' if name in COPIES or (epilogue and name == 'Section_01') else '100' if name in LABELS else '000'
            if ''.join(flags.groups()[1:]) != expected:
                raise ValueError(f'Unexpected profile in {name!r}, expected {expected}')
            profile.append(name)
    if not any(engine) or engine != profile or engine[0] != '':
        raise ValueError('Engine and profile transition histories differ or initial reset missing')
    return engine


def audit(folder, build):
    manifest = json.loads((folder/'manifest.json').read_bytes())
    env = manifest['overrides']
    if (manifest['status'] != 'captured' or manifest['build_sha256'] != build or
            env.get('KZSF_COURTYARD_PROFILE') != 'auto' or env.get('KZSF_BENCH_SECTION_TRACE') != '1' or
            any(k in env for k in ('GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL',
                                   'KZSF_TIMER_LABEL_LEVEL','GOW3_DISJOINT_TIMER_LABEL_WRITE',
                                   'GOW3_EPILOGUE_COPY'))):
        raise ValueError('Wrong build or profile override')
    return audit_events(json.loads((folder/'section-events.json').read_bytes()))


def check_scope(events, log, epilogue):
    """Both shared-section tests currently enter Section_01 during capture."""
    # A new scene manager can appear before its section object is populated.
    # Require only verified empty resets before the one nonempty entry.
    history = audit_events(events, epilogue=epilogue)
    if history[-1] != 'Section_01' or any(history[:-1]):
        raise ValueError('Expected a single fresh section entry')
    lines = [r['event'] for r in events if r['phase'] == 'capture']
    evidence = 3 if epilogue else 0
    expected = f'EpisodeScope: name=Section_01 evidence={evidence} active={int(epilogue)}'
    trace = [s for s in log.splitlines() if s.startswith(('EpisodeScope:', 'BenchSection:', 'SectionProfile:'))]
    if len(lines) != 2 or trace != [expected, *lines]:
        raise ValueError('Missing or ambiguous episode evidence')


def audit_scope(folder, build, epilogue, *, packaged=False):
    m = json.loads((folder/'manifest.json').read_bytes())
    env = m['overrides']
    route = m['route']
    if (m['status'] != 'captured' or not m.get('flight_verified') or m['build_sha256'] != build
            or m['level_asset_identity'] != (['epilogue'] if epilogue else ['behind_enemy_lines'])
            or (route['requested_chapter'], route['requested_checkpoint']) != ((10,1) if epilogue else (2,3))
            or env.get('KZSF_COURTYARD_PROFILE') != 'auto' or env.get('KZSF_BENCH_SECTION_TRACE') != '1'
            or ('GOW3_EPILOGUE_COPY' in env if packaged else env.get('GOW3_EPILOGUE_COPY') != '1')
            or any(k in env for k in ('GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL',
                                      'KZSF_TIMER_LABEL_LEVEL','GOW3_DISJOINT_TIMER_LABEL_WRITE'))):
        raise ValueError('Unexpected automatic episode controls')
    check_scope(json.loads((folder/'section-events.json').read_bytes()),
                (folder/'capture-errors.log').read_text(errors='replace'), epilogue)
    return m['level_asset_identity'][0]


if __name__ == '__main__':
    for folder in map(Path, sys.argv[2:]):
        print(folder.name, audit(folder, sys.argv[1]))
