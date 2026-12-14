#!/usr/bin/env python3
"""Execute a JSON plan sequentially; stop on the first failed capture."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from deck_bench import check_start_space, temperature


def commands(plan, root):
    runs = plan['runs']
    names = [r['name'] for r in runs]
    if plan.get('remove_private_caches') and any(r.get('cache_seed') in names for r in runs):
        raise ValueError('Cannot remove private caches used as cache seeds by this plan')
    if not runs or len(set(names)) != len(names):
        raise ValueError('Plan needs nonempty, unique run names')
    result = []
    for r in runs:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', r['name']):
            raise ValueError('Invalid run name')
        if (root / 'bench/runs' / r['name']).exists():
            raise ValueError('Plan would overwrite existing evidence: ' + r['name'])
        command = [sys.executable, '-B', '-u', str(Path(__file__).with_name('deck_bench.py')),
                   r['name'], '--root', str(root)]
        for key in ('seconds', 'warmup', 'resolution', 'profile', 'scenario', 'cache', 'cache_seed', 'max_temp', 'start_temp', 'build'):
            if key in r:
                command.extend(['--' + key.replace('_', '-'), str(r[key])])
        for key, value in r.get('env', {}).items():
            command.extend(['--env', key + '=' + str(value)])
        result.append(command)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan', type=Path)
    p.add_argument('--root', type=Path, default=Path('/home/deck/Games/Killzone'))
    a = p.parse_args()
    plan = json.loads(a.plan.read_text())
    failures = []
    for spec, command in zip(plan['runs'], commands(plan, a.root.resolve())):
        check_start_space(a.root)
        # Cool down with the game CLOSED. Never wait indefinitely or lower settings mid-run.
        start_limit = float(spec.get('start_temp', 60))
        if not 40 <= start_limit <= 65:
            raise ValueError('Start temperature must be within 40..65 C')
        deadline = time.monotonic() + 300
        while True:
            value = temperature()
            if value is None:
                raise RuntimeError('Temperature sensors unavailable; suite stopped')
            if value <= start_limit:
                break
            if time.monotonic() > deadline:
                raise RuntimeError(f'Deck did not cool to {start_limit:g} C in five minutes; suite stopped')
            print(f'Cooling with game closed: {value:.1f} C', flush=True)
            time.sleep(5)
        completed = subprocess.run(command)
        if completed.returncode:
            if not plan.get('continue_on_failure'):
                completed.check_returncode()
            # Continue only after the failed run's own cleanup has closed the game.
            deadline = time.monotonic()+10
            while subprocess.run(['pgrep', '-x', 'gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1 and time.monotonic()<deadline:
                time.sleep(.2)
            if subprocess.run(['pgrep', '-x', 'gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1:
                raise RuntimeError('Failed run left the game active; stopping survey')
            failures.append(dict(run=spec['name'], exit_code=completed.returncode))
            print('Survey failed level:', spec['name'], flush=True)
        if not completed.returncode and spec.get('promote_snapshot'):
            subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('deck_snapshot.py')),
                            spec['promote_snapshot'], '--root', str(a.root), '--from-run', spec['name']], check=True)
        if plan.get('remove_generated_out'):
            # Only regenerable linked game binaries; preserve saves, logs and captures.
            run = a.root.resolve() / 'bench/runs' / spec['name']
            out = run / 'user/out'
            if out.exists():
                from deck_retention import checked
                checked(run, out)
                for child in out.rglob('*'):
                    checked(run, child)
                shutil.rmtree(out)
                (run/'generated-out-removed.json').write_text(json.dumps({'path':'user/out','reason':'regenerable linked binaries after completed run'}))

        if plan.get('remove_private_caches') and not completed.returncode and spec.get('cache') in ('cold', 'seeded'):
            # Explicit disposable cold-run caches only; never shared or player caches.
            run = a.root.resolve() / 'bench/runs' / spec['name']
            deadline = time.monotonic() + 10
            while subprocess.run(['pgrep', '-x', 'gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1 and time.monotonic() < deadline:
                time.sleep(.2)
            if (run / 'active.lock').exists() or subprocess.run(['pgrep', '-x', 'gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1:
                raise RuntimeError('Refusing cache cleanup while game/run remains active')
            manifest = json.loads((run / 'manifest.json').read_text())
            if manifest.get('status') != 'captured' or manifest.get('cache_state') not in ('cold', 'seeded'):
                raise RuntimeError('Refusing cleanup of unverified cold run')
            from deck_retention import checked
            from deck_bench import tree_hash
            if plan.get('require_catalog_match_for_cleanup'):
                import zlib
                runtime = a.root.resolve() / 'bench/builds' / spec['build']
                catalog = runtime / 'squashfs-root/usr/share/kzsf/shader-catalog/catalog.json'
                expected = {item['name']: item['crc32'] for item in json.loads(catalog.read_text())['files']}
                cache = run / 'cold-gpu-cache/cache/CUSA00190'
                observed = {p.name: zlib.crc32(p.read_bytes()) for p in cache.iterdir()
                            if p.is_file() and (p.suffix in ('.key', '.spv', '.meta') or p.name == 'profile.bin')}
                recipes_preserved = bool(expected) and expected == observed
                if plan.get('archive_extra_recipes') and expected:
                    import zipfile
                    # Preserve changed recipes as well as new names. A catalog
                    # entry absent from this run has no private file to preserve.
                    extra = sorted(name for name, crc in observed.items()
                                   if expected.get(name) != crc)
                    if extra:
                        archive = run / 'extra-shader-recipes.zip'
                        temporary = archive.with_suffix('.zip.part')
                        with zipfile.ZipFile(temporary, 'x') as bundle:
                            for name in extra:
                                checked(run, cache / name)
                                bundle.write(cache / name, name)
                        with zipfile.ZipFile(temporary) as bundle:
                            if (bundle.testzip() or bundle.namelist() != extra
                                    or any(bundle.read(name) != (cache / name).read_bytes() for name in extra)):
                                raise ValueError('Archived shader recipes differ from private cache')
                        temporary.replace(archive)
                    recipes_preserved = True
                if not recipes_preserved:
                    print('Keeping private cache for shader catalog review:', run.name, flush=True)
                    continue
            removed = {}
            for leaf in ('cold-cache', 'cold-gpu-cache'):
                target = run / leaf
                if not target.exists():
                    continue
                checked(run, target)
                for child in target.rglob('*'):
                    checked(run, child)
                removed[leaf] = tree_hash(target)
                shutil.rmtree(target)
            (run / 'private-caches-removed.json').write_text(json.dumps(dict(
                reason='Explicit disposable private cache; source seed is outside this plan and preserved', trees=removed)))

    if failures:
        raise RuntimeError('Survey incomplete: ' + json.dumps(failures))


if __name__ == '__main__':
    main()
