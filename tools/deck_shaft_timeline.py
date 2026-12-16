"""Save per-key startup and runtime evidence without downloading entire game logs."""
from pathlib import Path
import json
import re
import shlex

from deck_ab_report import SHAFT_KEYS, MAINTENANCE_KEYS, PROLOGUE_KEYS, CATALOG_TARGETS, STREET_KEYS, WELD_KEYS


SURVEY_TARGETS = ('0203', '0603', '0604', '0703', '0905')


def pipeline_keys(run):
    if run.startswith('priority-'):
        card = run.split('-')[-1]
        if card not in SURVEY_TARGETS:
            raise ValueError('No verified survey target')
        return SHAFT_KEYS if card == '0703' else (CATALOG_TARGETS['catalog-'+card],)
    if '-0203-forest-' in run:
        return ('ec277a7ee3ac9b15',)
    if '-0704-residual-' in run:
        return ('e09299ebb26ebb19',)
    if '-0701-bundle-' in run:
        return WELD_KEYS
    if '-0604-bundle-' in run:
        return STREET_KEYS
    if '-0604-streets-' in run:
        return ('789a03c6d9282c6e',)
    if '-0603-roof-' in run:
        return ('7f7bb09dd2a47932',)
    if re.search(r"-0102-(prologue|exchange)-", run):
        return PROLOGUE_KEYS
    return MAINTENANCE_KEYS if re.search(r"-0704-(warm|triplet|reuse)-", run) else SHAFT_KEYS


def filtered_timelines(run, lines):
    keys = pipeline_keys(run)
    flips = [int(m[1]) for line in lines if (m := re.match(r'^LatencyFrame ts_us=(\d+) ', line))]
    if len(flips) != 1 or 'Pipeline startup: precompiling the cached pipelines before the game' not in lines:
        raise ValueError('Missing startup markers')
    base = [x for x in lines if x.startswith(('LatencyFrame ', 'Pipeline startup:'))]
    rows = {k: [] for k in keys}
    for line in lines:
        if line.startswith('[compile-stage]'):
            match = re.fullmatch(r'\[compile-stage\] kind=pipeline key=([a-f0-9]{16}) stage=\w+ ms=\d+\.\d+ end_us=\d+', line)
            if not match or match[1] not in rows:
                raise ValueError('Invalid filtered pipeline stage')
            rows[match[1]].append(line)
    return {k: dict(run=run, key=k, first_flip_us=flips[0], source=base + stages)
            for k, stages in rows.items()}


def collect_shaft(client, sftp, bench, folder):
    folder = Path(folder)
    name = folder.name
    survey_shaft = (re.fullmatch(r'priority-[0-9]+-[0-9]+(?:-1)*-[0-9]{4}', name)
                    and name.split('-')[-1] in SURVEY_TARGETS)
    if not survey_shaft and not re.fullmatch(r'(coverage|platform)-[0-9-]+(0203-forest|0703-(shaft|warm)|0704-(warm|triplet|reuse|residual)|0102-(prologue|exchange)|0603-roof|0701-bundle|0604-(streets|bundle))-[1234][ab]', name):
        raise ValueError('Unexpected run name')
    root = bench.rstrip('/') + '/runs/' + name
    with sftp.open(root + '/manifest.json') as stream:
        m = json.load(stream)
    if m['status'] != 'captured' or m != json.loads((folder/'manifest.json').read_bytes()):
        raise ValueError('Unmatched capture')
    path = root + '/user/logs/'
    log, = sftp.listdir(path)
    pattern = '^\\[compile-stage\\] kind=pipeline key=(' + '|'.join(pipeline_keys(name)) + ') '
    cmd = ('cd ' + shlex.quote(path + log) +
           " && grep -m1 '^LatencyFrame ts_us=' game.log && grep -m1 '^Pipeline startup:' game.log"
           " && { grep -E " + shlex.quote(pattern) + ' errors.log || test $? = 1; }')
    _, out, err = client.exec_command(cmd)
    lines = out.read().decode().splitlines()
    if out.channel.recv_exit_status():
        raise OSError(err.read().decode()[-200:])
    for key, data in filtered_timelines(name, lines).items():
        target = folder / ('pipeline-timeline.json' if len(pipeline_keys(name)) == 1 else f'pipeline-timeline-{key}.json')
        if target.exists():
            if json.loads(target.read_bytes()) != data:
                raise ValueError('Conflicting timeline')
            continue
        with target.open('x') as stream:
            json.dump(data, stream, indent=2)

