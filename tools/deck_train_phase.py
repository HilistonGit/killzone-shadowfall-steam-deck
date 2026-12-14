"""Check the comparable gameplay phase on the recorded 05-02 melee route."""
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


def review_train_phase(folder):
    manifest = json.loads((folder / 'manifest.json').read_bytes())
    route = manifest.get('route') or {}
    if (route.get('requested_chapter'), route.get('requested_checkpoint')) != (5, 2):
        return None
    entry_only = route.get('train_entry_only') is True
    name = 'deck_train_entry_reference.json' if entry_only else 'deck_train_reference.json'
    reference = json.loads(Path(__file__).with_name(name).read_bytes())
    scheduled = route.get('screenshots_s', [])
    schedule_matches = all(scheduled.count(reference['screenshots_s'][int(i)]) == 1
                           for i in reference['anchors'])
    if route.get('capture') != reference['capture'] or not schedule_matches:
        if not entry_only:
            return None
        result = dict(reference=reference['reference_run'], phase_matched=False,
                      scope='pre-input entry', reason='Unexpected input or screenshot schedule')
        (folder / 'train-phase.json').write_text(json.dumps(result, indent=2))
        return result

    errors = {}
    for index, pixels in reference['anchors'].items():
        actual_index = scheduled.index(reference['screenshots_s'][int(index)])
        screenshot = folder / f'route-{actual_index:03}.png'
        if not screenshot.is_file():
            errors[index] = None
            continue
        expected = Image.frombytes('RGB', (16, 9), bytes.fromhex(pixels))
        with Image.open(screenshot) as image:
            width, height = image.size
            center = image.crop((width*.1, height*.18, width*.9, height*.82))
            actual = center.convert('RGB').resize(expected.size, Image.Resampling.BOX)
        errors[index] = sum(ImageStat.Stat(ImageChops.difference(actual, expected)).mean) / 3

    # All verified successful passages stayed below 23 units on every anchor.
    # Divergent replays differed by over 65 at seconds 17 and 31.
    threshold = reference.get('threshold', 30)
    matched = all(value is not None and value <= threshold for value in errors.values())
    result = dict(reference=reference['reference_run'], phase_matched=matched,
                  mean_rgb_errors=errors, threshold=threshold)
    if entry_only:
        result['scope'] = 'pre-input entry'
    (folder / 'train-phase.json').write_text(json.dumps(result, indent=2))
    return result
