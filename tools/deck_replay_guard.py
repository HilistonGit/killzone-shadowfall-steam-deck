"""Run the offline replay helper under the same 80 C ceiling as the game."""
from pathlib import Path
import subprocess
import sys
import time


def check_temperature():
    values = []
    for sensor in Path('/sys/class/hwmon').glob('hwmon*/temp*_input'):
        try:
            values.append(int(sensor.read_text()))
        except (ValueError, OSError):
            continue
    if not values or max(values) > 80000:
        raise RuntimeError(f'Replay temperature check failed: {max(values, default=None)} mC')


if __name__ == '__main__':
    check_temperature()
    replay = subprocess.Popen(sys.argv[1:])
    try:
        while replay.poll() is None:
            check_temperature()
            time.sleep(.5)
        sys.exit(replay.returncode)
    finally:
        if replay.poll() is None:
            replay.kill()
            replay.wait()
