"""Collect verified, completed priority runs over the existing SSH session."""
import json
from pathlib import Path
import re
from stat import S_ISREG

from PIL import Image, ImageDraw

from deck_grounded_report import screen
from deck_visual_noise import distributed_noise_score


def collect(sftp, bench, output, run):
    key = run['name']
    if not re.fullmatch(r'priority-[0-9-]+', key):
        raise ValueError('Unsafe survey run name')
    remote = bench.rstrip('/') + '/runs/' + key
    with sftp.open(remote + '/manifest.json') as src:
        manifest = json.load(src)
    if manifest['status'] != 'captured' or manifest['build_sha256'] != run['build']:
        raise ValueError('Incomplete run or unexpected build')
    folder = Path(output) / key
    folder.mkdir(exist_ok=True, parents=True)
    for entry in sftp.listdir_attr(remote):
        filename = entry.filename
        if not S_ISREG(entry.st_mode) or not re.fullmatch(r'[a-zA-Z0-9_.-]+', filename):
            continue
        if not filename.endswith(('.json', '.png', '.csv', '.jsonl', 'capture-game.log',
                                  'capture-errors.log', 'catalog-startup.log', 'extra-shader-recipes.zip')):
            continue
        dest = folder / filename
        if dest.exists() and dest.stat().st_size == entry.st_size:
            continue
        part = folder / (filename + '.part')
        sftp.get(remote + '/' + filename, str(part))
        if part.stat().st_size != entry.st_size:
            raise OSError('Incomplete download')
        part.replace(dest)
    return summarize(folder)


def summarize(folder, phases=None):
    report = screen(folder, phases)
    manifest = json.loads((folder / 'manifest.json').read_text())
    mode = manifest.get('overrides', {}).get('GOW3_BENCH_FOLLOW')
    route = manifest.get('route', {})
    card = (route.get('requested_chapter'), route.get('requested_checkpoint'))
    if mode:
        from deck_follow import check
        try:
            poses = json.loads((folder / 'flight-proof.json').read_text())['poses']
            report['anchor'] = check((folder / 'capture-errors.log').read_text(errors='replace'), poses, mode, card)
        except (ValueError, KeyError, FileNotFoundError) as error:
            report.update(rank=[], rejected_flight=str(error))
    if manifest.get('overrides', {}).get('GOW3_BENCH_PLAYER_GUARD') == '1':
        counts = re.findall(r'BenchPlayerGuard player=(\d+) forwarded=(\d+)',
                            (folder / 'capture-errors.log').read_text(errors='replace'))
        if not counts:
            report.update(rank=[], rejected_flight='Requested player guard was not observed')
        else:
            report['player_guard'] = dict(player=int(counts[-1][0]), forwarded=int(counts[-1][1]))
    if report['rank'] and all((folder / f).is_file() for f in ('telemetry.json', 'events.json')):
        from deck_visible_stalls import review
        report['visible_stalls'] = review(folder, phases)
    images = sorted(folder.glob('route-*.png'))
    scores = []
    if images:
        sheet = Image.new('RGB', (640, 110 * ((len(images) + 3) // 4)))
        for index, path in enumerate(images):
            with Image.open(path) as im:
                scores.append((round(distributed_noise_score(im), 2), path.name))
                im.thumbnail((160, 90))
                x, y = index % 4 * 160, index // 4 * 110
                sheet.paste(im, (x, y))
                ImageDraw.Draw(sheet).text((x, y + 90), path.name)
        sheet.save(folder / 'sheet.jpg')
    report.update(noise=max(scores, default=None))
    (folder / 'grounded-windows.json').write_text(json.dumps(report, indent=2))
    return report
