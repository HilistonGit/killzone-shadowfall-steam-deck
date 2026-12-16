"""Report paired priority windows only with identical input, controls and cache seed."""
import json
from pathlib import Path
import sys
from deck_native_survey import PRIORITY, survey

FIELDS = ('snapshot_sha256','resolution','profile','continuous_cpu_gpu','renderdoc_layer',
          'interactive','display_mode','overrides','duration_s','warmup_s','route','os_release',
          'settings_sha256','frame_generation','cache_state','cache_seed','temperature_limit_c',
          'hz','capture_tool_sha256','profiler_helper_sha256','gpu_clock_policy')


def paired(a,b):
    changed = [key for key in FIELDS if key not in a or key not in b or a[key] != b[key]]
    if changed:
        raise ValueError('Different controls: '+','.join(changed))
    if a['build_sha256'] == b['build_sha256']:
        raise ValueError('Same build')
    for m in (a,b):
        if m['overrides'].get('KZSF_COURTYARD_PROFILE') != 'auto':
            raise ValueError('No automatic profile selection')


def compare(root, before, after):
    surveys = [survey(root, prefix) for prefix in (before,after)]
    output = dict(builds=[s['build'] for s in surveys], pairs={}, excluded={})
    for card in PRIORITY:
        rows = [s['results'].get(card) for s in surveys]
        try:
            if not all(rows):
                raise ValueError('Missing capture')
            for row in rows:
                if row.get('rejection') or not row.get('stats'):
                    raise ValueError(row.get('rejection') or 'Missing frame data')
            paired(*(json.loads((root/r['run']/'manifest.json').read_bytes()) for r in rows))
            values = [r['stats'] for r in rows]
            keys = ('fps','p95','p99','peak','over50','over100_outside_shots')
            result = {k:[v[k] for v in values] for k in keys}
            result['worst_5s'] = [v['lowest_flip_rate_5s'] for v in values]
            result['runs'] = [r['run'] for r in rows]
            if card == '04-01':
                result['phases'] = {
                    phase: {k:[row['phases'][phase]['stats'][k] for row in rows] for k in keys}
                    for phase in ('cinematic','controlled')}
            output['pairs'][card] = result
        except ValueError as exc:
            output['excluded'][card] = str(exc)
    return output


if __name__ == '__main__':
    report = compare(Path(sys.argv[1]), *sys.argv[2:])
    print(json.dumps(report,indent=2,allow_nan=False))
    sys.exit(1 if report['excluded'] else 0)
