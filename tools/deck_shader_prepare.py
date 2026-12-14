"""Validate standalone preparation. Never equate observed recipes with all game shaders."""
import re

def validate_preparation(code, log):
    if 'Shader catalog: NOT prepared' in log:
        raise RuntimeError('Supplied shader catalog was rejected; local cache is not proof of preparation')
    matches = re.findall(r'Pipeline preparation complete: expected=(\d+) ready=(\d+) driver_saved=(\d+) coverage=observed-only', log)
    if code != 0 or len(matches) != 1:
        raise RuntimeError('Preparation failed or completion marker is missing/ambiguous')
    expected, ready, saved = map(int, matches[0])
    if not expected or ready != expected or saved != 1:
        raise RuntimeError('Incomplete known pipeline preparation or unsaved driver cache')
    return dict(expected=expected, ready=ready, driver_saved=True, coverage='observed-only')
