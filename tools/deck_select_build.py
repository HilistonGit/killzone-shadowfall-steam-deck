"""Switch the existing Deck shortcut's two build selectors while the runner is idle."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile


def verify(bench, digest):
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('Invalid build hash')
    folder = bench / 'builds' / digest
    if folder.resolve() != folder or (folder/'source.sha256').read_text().strip() != digest:
        raise ValueError('Unexpected runtime directory or source')
    for rel in ('squashfs-root/AppRun', 'game.AppImage'):
        p = folder / rel
        if p.is_symlink() or not p.is_file() or not os.access(p, os.X_OK):
            raise ValueError('Missing executable ' + rel)
    h = hashlib.sha256()
    with (folder/'game.AppImage').open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    if h.hexdigest() != digest:
        raise ValueError('AppImage digest mismatch')


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.chmod(tmp.name, path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def select(bench, old, new, apply=False):
    paths = [bench/name for name in ('native-display-build.sha256', 'player-build.sha256')]
    if any(p.is_symlink() or p.read_text().strip() != old for p in paths):
        raise ValueError('Selector mismatch')
    verify(bench, old)
    verify(bench, new)
    if not apply:
        return
    original = [p.read_bytes() for p in paths]
    updated = (new + '\n').encode()
    changed = []
    try:
        for p, data in zip(paths, original):
            if p.read_bytes() != data:
                raise RuntimeError('Selector changed')
            replace(p, updated)
            changed.append((p, data))
        if any(p.read_bytes() != updated for p in paths):
            raise RuntimeError('Selector readback failed')
    except BaseException:
        for p, data in reversed(changed):
            replace(p, data)
        raise


def main():
    import fcntl
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    bench = Path.home() / 'Games/Killzone/bench'
    with (bench/'runner.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((bench/n).exists() for n in ('steam-suite-active.json','steam-suite-request.json')) or (
                subprocess.run(['pgrep','-x','gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1):
            raise RuntimeError('Deck busy')
        select(bench, args.old, args.new, args.apply)
    print('Switched' if args.apply else 'Verified', args.old, args.new)


if __name__ == '__main__':
    main()
