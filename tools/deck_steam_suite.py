"""Run a queued benchmark plan under Steam's actual Gaming Mode environment."""
import json
import subprocess
import sys
from pathlib import Path

root = Path('/home/deck/Games/Killzone')
request = root / 'bench/steam-suite-request.json'
active = request.with_name('steam-suite-active.json')
request.rename(active)
spec = json.loads(active.read_text())
code = 1
try:
    with Path(spec['log']).open('w') as log:
        code = subprocess.call([sys.executable, '-B', '-u', str(root/'deck_bench_suite.py'),
                                spec['plan'], '--root', str(root)], stdout=log, stderr=subprocess.STDOUT)
finally:
    Path(spec['status']).write_text(json.dumps({'exit_code': code}))
    active.unlink()
sys.exit(code)
