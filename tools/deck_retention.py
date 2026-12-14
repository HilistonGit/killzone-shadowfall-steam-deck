"""Remove explicitly processed, unreferenced benchmark payloads; keep compact provenance."""
import argparse
import json
from pathlib import Path
import shutil
import time

KEEP = {'manifest.json', 'metrics.json', 'telemetry-summary.json', 'events.json',
        'retention.json', 'cleanup.json', 'abort.json', 'profiler-tools.json',
        'renderdoc-captures.json', 'rdc-archived-to-D.json'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def runs(root):
    # Only run folders at depth one (Deck) or two (Windows suite/run).
    for manifest in list(root.glob('*/manifest.json')) + list(root.glob('*/*/manifest.json')):
        yield manifest.parent


def checked(root, path):
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or path.resolve() == root.resolve():
        raise ValueError('Refusing path outside retention root or symlink: ' + str(path))
    if hasattr(path, 'is_junction') and path.is_junction():
        raise ValueError('Refusing junction: ' + str(path))


def mark(root, folder, reason):
    checked(root, folder)
    if folder not in list(runs(root)):
        raise ValueError('Not a benchmark run')
    if read(folder / 'manifest.json').get('status') not in ('captured', 'failed'):
        raise ValueError('Cannot retire an active run')
    marker = folder / 'retention.json'
    checked(root, marker)
    rule = read(marker) if marker.exists() else {'references': [], 'keep': False}
    rule.update(processed=True, reason=reason, marked_utc=time.time())
    marker.write_text(json.dumps(rule, indent=2))


def pin(folder, reference):
    marker = folder / 'retention.json'
    checked(folder, marker)
    rule = read(marker) if marker.exists() else {'processed': False, 'keep': False}
    rule['references'] = sorted(set(rule.get('references', []) + [str(reference)]))
    marker.write_text(json.dumps(rule, indent=2))


def sweep(root, apply=False):
    root = root.resolve()
    deleted = []
    for folder in runs(root):
        checked(root, folder)
        marker = folder / 'retention.json'
        if not marker.is_file():
            continue  # Unknown/unreviewed data are protected by default.
        checked(root, marker)
        rule = read(marker)
        if not rule.get('processed') or rule.get('keep') or rule.get('references'):
            continue
        manifest = read(folder / 'manifest.json')
        if manifest.get('status') not in ('captured', 'failed') or (folder / 'active.lock').exists():
            continue
        targets = [p for p in folder.iterdir() if p.name not in KEEP]
        # Validate the complete tree before performing ANY deletion in this run.
        for target in targets:
            checked(root, target)
            if target.is_dir():
                for child in target.rglob('*'):
                    checked(root, child)
        size = sum(p.stat().st_size for t in targets for p in ([t] if t.is_file() else t.rglob('*')) if p.is_file())
        record = {'run': folder.name, 'bytes': size, 'targets': [p.name for p in targets], 'utc': time.time()}
        if apply and targets:
            for target in targets:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            (folder / 'cleanup.json').write_text(json.dumps(record, indent=2))
        if targets:
            deleted.append(record)
    return deleted


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--processed', type=Path)
    p.add_argument('--reason')
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    if a.root.name == 'runs':
        import fcntl
        lock = (a.root.parent / 'runner.lock').open('a')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if a.processed:
        if not a.reason:
            p.error('--processed requires --reason')
        mark(a.root.resolve(), a.processed.resolve(), a.reason)
    print(json.dumps(sweep(a.root, a.apply), indent=2))


if __name__ == '__main__':
    main()
