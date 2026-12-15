"""Flag noisy screenshots in a collected run for visual review on the host."""
import json
from pathlib import Path


def distributed_noise_score(image):
    """Measure fine grain present in at least five of six separated scene tiles."""
    from PIL import ImageChops, ImageFilter, ImageStat

    width, height = image.size
    side = min(64, width // 4, height // 4)
    if side < 3:
        return 0.0
    scores = []
    for x, y in ((.22, .25), (.45, .30), (.66, .35), (.25, .55), (.51, .55), (.71, .58)):
        left, top = int(x * width), int(y * height)
        tile = image.crop((left, top, left + side, top + side)).convert('L')
        residual = ImageChops.difference(tile, tile.filter(ImageFilter.MedianFilter(3)))
        scores.append(ImageStat.Stat(residual).mean[0])
    return sorted(scores)[1]


def chapter7_noise_signature(image):
    """Measure the observed 128-pixel horizontal repetition in the checkpoint wall."""
    from math import sqrt

    width, height = image.size
    if (width, height) == (256, 32):
        tile = image.convert('L')
    elif width == 1280 and height in (720, 800):
        top = 160 + (height - 720) // 2
        tile = image.crop((250, top, 250 + 256, top + 32)).convert('L')
    else:
        return None
    pixels = tile.load()

    def detail(x, y):
        return (4 * pixels[x, y] - pixels[x - 1, y] - pixels[x + 1, y]
                - pixels[x, y - 1] - pixels[x, y + 1]) / 4

    count = 0
    sx = sy = sxx = syy = sxy = 0.0
    for y in range(1, tile.height - 1, 3):
        for x in range(1, tile.width - 129, 3):
            a, b = detail(x, y), detail(x + 128, y)
            sx += a
            sy += b
            sxx += a * a
            syy += b * b
            sxy += a * b
            count += 1
    vx = max(0.0, sxx - sx * sx / count)
    vy = max(0.0, syy - sy * sy / count)
    corr = (sxy - sx * sy / count) / sqrt(vx * vy) if vx and vy else 0.0
    return dict(correlation=round(corr, 3), candidate=corr > .35 and min(vx, vy) > count * 8**2)


def native_windows(manifest, frames):
    """Bracket candidate runs in capture order. Never bridge missing images."""
    by_file = {f['file']: f for f in frames}
    rows = manifest['frames']
    names = [row['file'] for row in rows]
    if len(set(names)) != len(names):
        raise ValueError('duplicate image in native burst')
    states = []
    for name in names:
        frame = by_file.get(name)
        sig = frame and frame.get('chapter7_noise_signature')
        states.append(None if not sig else bool(sig['candidate']))
    windows = []
    i = 0
    while i < len(rows):
        if not states[i]:
            i += 1
            continue
        start = i
        while i < len(rows) and states[i]:
            i += 1
        windows.append(dict(first=rows[start], last=rows[i - 1], count=i - start,
                            before=rows[start - 1] if start and states[start - 1] is False else None,
                            after=rows[i] if i < len(rows) and states[i] is False else None))
    return dict(complete=bool(rows) and len(rows) == manifest['requested'] == manifest['saved']
                and None not in states, windows=windows,
                unscored=[n for n, state in zip(names, states) if state is None])


def scan_run(folder, threshold=8.0):
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    folder = Path(folder)
    frames = []
    for path in sorted(folder.glob('*.png')):
        with Image.open(path) as image:
            signature = chapter7_noise_signature(image)
            distributed = distributed_noise_score(image)
            width, height = image.size
            region = image.crop((width * 200 // 1280, height * 160 // 800,
                                 width * 1000 // 1280, height * 560 // 800)).convert('L')
            residual = ImageChops.difference(region, region.filter(ImageFilter.MedianFilter(3)))
            score = ImageStat.Stat(residual).mean[0]
        frames.append({'file': path.name, 'score': round(score, 3), 'distributed_score': round(distributed, 3),
                       'chapter7_noise_signature': signature, 'distributed_candidate': distributed >= 8.0,
                       'review': score >= threshold or distributed >= 8.0 or bool(signature and signature['candidate'])})
    # RenderDoc embeds a JPEG of the captured frame in the file header.
    # Inspect that image directly so a nearby screenshot cannot identify the wrong capture.
    from io import BytesIO

    captures = []
    for path in sorted(folder.glob('*.rdc')):
        with path.open('rb') as stream:
            header = stream.read(2 * 1024 * 1024)
        start = header.find(bytes.fromhex('ffd8ff'))
        end = header.find(bytes.fromhex('ffd9'), start + 3)
        capture = {'file': path.name, 'chapter7_noise_signature': None}
        if start >= 0 and end > start:
            try:
                with Image.open(BytesIO(header[start:end + 2])) as image:
                    capture['chapter7_noise_signature'] = chapter7_noise_signature(image)
            except OSError:
                pass
        captures.append(capture)
    report = {'threshold': threshold, 'frames': frames, 'renderdoc_previews': captures,
              'scope': 'Saved screenshots and available RenderDoc JPEG previews'}
    burst = folder / 'native-burst.json'
    if burst.exists():
        report['native_burst'] = native_windows(json.loads(burst.read_text()), frames)
    (folder / 'visual-noise-review.json').write_text(json.dumps(report, indent=2))
    return [frame['file'] for frame in frames if frame['review']]
