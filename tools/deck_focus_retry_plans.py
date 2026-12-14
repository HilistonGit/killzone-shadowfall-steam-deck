"""Prepare one fresh Steam launch per foreground failure in a completed survey."""
import argparse
import hashlib
import json
from pathlib import Path


def prepare(source, suite, destination):
    plan = json.loads(source.read_bytes())
    recorded = json.loads((suite / 'plan.json').read_bytes())
    output = []
    for run in plan['runs']:
        matches = [r for r in recorded['runs'] if r['name'].endswith('-' + run['name'])]
        if len(matches) != 1:
            raise ValueError(f"Cannot match recorded run {run['name']}")
        actual = matches[0]
        try:
            manifest = json.loads((suite / actual['name'] / 'manifest.json').read_bytes())
        except FileNotFoundError:
            # No recorded outcome yet. A missing manifest is not a focus failure.
            continue
        if manifest.get('status') != 'failed' or not manifest.get('error', '').startswith(
                'Native game window is not foreground in Gamescope;'):
            continue
        scenario = (source.parent / run['scenario']).resolve()
        if hashlib.sha256(scenario.read_bytes()).hexdigest() != Path(actual['scenario']).stem:
            raise ValueError(f"Scenario changed for {run['name']}")
        spec = dict(actual, name=run['name'], scenario=str(scenario))
        retry = {k: v for k, v in recorded.items() if k in (
            'remove_generated_out', 'remove_private_caches', 'archive_extra_recipes',
            'require_catalog_match_for_cleanup', 'review_checkpoint_starts')}
        retry['runs'] = [spec]
        path = destination / (actual['name'] + '-focus-retry.json')
        output.append((path, json.dumps(retry, indent=2) + '\n'))
    for path, content in output:
        if path.exists() and path.read_text() != content:
            raise ValueError(f'Retry plan already exists with different settings: {path}')
    destination.mkdir(parents=True, exist_ok=True)
    for path, content in output:
        if not path.exists():
            with path.open('x') as stream:
                stream.write(content)
        print(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'suite', 'destination'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    prepare(args.source, args.suite, args.destination)
