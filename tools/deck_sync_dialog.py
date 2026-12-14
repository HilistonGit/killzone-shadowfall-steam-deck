"""Confirm the recognised Steam sync warning for the pending benchmark request."""
import hashlib
import io
import json
import re
import shlex
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

TOOLS = Path(__file__).resolve().parent
BENCH = "/home/deck/Games/Killzone/bench"
LOG = "/home/deck/.local/share/Steam/logs/console_log.txt"


# Wake an idle Big Picture surface once. A later screenshot must still match.
WAKE_BIG_PICTURE = """
import os, re, subprocess, time
from pathlib import Path
from evdev import UInput, ecodes as e
pid = subprocess.check_output(['pgrep', '-xo', 'steam'], text=True).strip()
env = dict(os.environ)
for item in Path('/proc', pid, 'environ').read_bytes().split(bytes(1)):
    key, _, value = item.partition(b'=')
    if key in (b'DISPLAY', b'XAUTHORITY'):
        env[key.decode()] = os.fsdecode(value)
def prop(*args):
    return subprocess.check_output(['xprop', *args], env=env, text=True).strip()
if prop('-root', 'GAMESCOPE_FOCUSABLE_APPS') != 'GAMESCOPE_FOCUSABLE_APPS(CARDINAL) = 769':
    raise SystemExit()
window = prop('-root', 'GAMESCOPE_FOCUSED_WINDOW').split(' = ')[-1]
if not window.isdecimal() or 'steamwebhelper' not in prop('-id', window, 'WM_CLASS'):
    raise SystemExit()
with UInput({e.EV_REL: [e.REL_X, e.REL_Y], e.EV_KEY: [e.BTN_LEFT]}, name='Deck benchmark wake pointer') as pointer:
    time.sleep(.6)
    for dx in (2, -2):
        pointer.write(e.EV_REL, e.REL_X, dx)
        pointer.syn()
        time.sleep(.1)
"""


def checked_backup():
    for manifest in sorted((TOOLS.parents[1] / "environment/backups").glob("*/sha256.json"), reverse=True):
        files = json.loads(manifest.read_text())
        if not (any(k.endswith("checkpointdata.dat") for k in files)
                and any("killzone" in k.lower() and k.endswith("controller_neptune.vdf") for k in files)):
            continue
        if all((manifest.parent / k).is_file() and hashlib.sha256((manifest.parent / k).read_bytes()).hexdigest() == v
               for k, v in files.items()):
            return True
    return False


def approved_image(image):
    if image.size != (1280, 800):
        return False
    with Image.open(TOOLS / "deck-steam-sync-dialog.png") as template:
        crop = image.convert("RGB").crop((175, 247, 1110, 551))
        # Separately require the warning text and both buttons with Launch selected.
        for box in ((0, 0, 935, 214), (8, 239, 446, 299), (486, 239, 922, 299)):
            diff = ImageChops.difference(crop.crop(box), template.crop(box))
            if max(ImageStat.Stat(diff).mean) > 3:
                return False
    return True


def confirm_sync(ssh, sftp, plan, wake_attempted=None):
    def output(command):
        _, stdout, stderr = ssh.exec_command(command, timeout=15)
        data = stdout.read()
        if stdout.channel.recv_exit_status():
            raise RuntimeError(stderr.read().decode(errors="replace"))
        return data

    def pending():
        try:
            with sftp.open(BENCH + "/steam-suite-request.json") as f:
                if json.load(f).get("plan") != plan:
                    return False
        except FileNotFoundError:
            return False
        lines = output("tail -n 120 " + LOG).decode(errors="replace").splitlines()
        actions = [line for line in lines if "GameAction [" in line]
        return bool(actions and re.search(r'AppID 2711270759, ActionID \d+\].*waiting for user response to SynchronizingControllerConfig "syncfailed"', actions[-1]))

    if not pending() or not checked_backup():
        return False
    command = """
import os, subprocess, tempfile, time, sys
from pathlib import Path
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'dialog.png'
    env = dict(os.environ, WAYLAND_DISPLAY='gamescope-0', XDG_RUNTIME_DIR='/run/user/1000')
    subprocess.run(['gamescopectl', 'screenshot', str(path)], env=env, capture_output=True, check=True, timeout=5)
    for _ in range(50):
        if path.exists() and path.read_bytes().endswith(bytes.fromhex('49454e44ae426082')):
            sys.stdout.buffer.write(path.read_bytes())
            break
        time.sleep(.1)
"""
    data = output("python3 -B -c " + shlex.quote(command))
    if not data or not pending():
        return False
    if not approved_image(Image.open(io.BytesIO(data))):
        if wake_attempted is not None and plan not in wake_attempted:
            wake_attempted.add(plan)
            output("python3 -B -c " + shlex.quote(WAKE_BIG_PICTURE))
        return False
    press = """
from evdev import UInput, ecodes as e
import time
with UInput({e.EV_KEY: [e.KEY_ENTER, e.KEY_SPACE, e.KEY_A, e.KEY_LEFTCTRL]}, name='Deck bench confirmation keyboard') as keyboard:
    time.sleep(.5)
    for value in (1, 0):
        keyboard.write(e.EV_KEY, e.KEY_ENTER, value)
        keyboard.syn()
        time.sleep(.08)
"""
    output("python3 -B -c " + shlex.quote(press))
    return True
