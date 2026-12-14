#!/usr/bin/env python3
"""Ordinary Gaming Mode launch with persistent progress and a thermal cutoff."""
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_BUILD = "b56d9d5aef0a9996a59bf1e25c5466358a1fd990dc4123a528856f79fe3b2687"
PLAYER_ENV = {'GAMESCOPE_WSI_MIN_IMAGE_COUNT': '1',
 'GOW3_BENCH_CHAPTERS': '1',
 'GOW3_COMPILE_DIAG': '0',
 'GOW3_CONSTANT_RING_DEMAND_POLL': '1',
 'GOW3_DETILE_PREWARM': '1',
 'GOW3_DRAW_DISTANCE': '0',
 'GOW3_DRAW_PIPE': '1',
 'GOW3_IMAGE_RESERVE_MB': '4096',
 'GOW3_INPUT_LATENCY_TRACE': '0',
 'GOW3_KEY_MAP': 'up=,down=,left=,right=',
 'GOW3_LANGUAGE': '8',
 'GOW3_NATIVE_UI_720': '1',
 'GOW3_OWL_DPAD': '1',
 'GOW3_PAD_MAP': 'swipe_up=,swipe_down=,swipe_left=,swipe_right=',
 'GOW3_PIPELINE_LIBRARY': '1',
 'GOW3_PIPELINE_MISS_DRIVER_CACHE': '0',
 'GOW3_PRECOMPILE': '1',
 'GOW3_PRESENT_FEEDBACK': '0',
 'GOW3_PRESENT_THREAD': '0',
 'GOW3_PRESENT_TIMING': '0',
 'GOW3_STAGING_HOST_COMPACT': '0',
 'GOW3_STAGING_HOST_IDLE_FRAMES': '3000',
 'GOW3_STAGING_KEEP_MB': '512',
 'GOW3_STAGING_PREWARM_MB': '128',
 'GOW3_STAGING_RESERVE_LAYOUT': 'h:16:9,h:24:1,h:32:1,h:160:1,d:16:4,d:24:2,d:32:1',
 'GOW3_STATIC_DISTANCE': '45',
 'GOW3_STATIC_MAX_EXTENT': '32',
 'GOW3_STATIC_OCCLUSION': '0',
 'GOW3_SUBMIT_DONE_WAIT': '1',
 'GOW3_TEXTURE_EARLY_COPY': '0',
 'GOW3_TEXTURE_PRELOAD': '1',
 'GOW3_TEXTURE_PRELOAD_TTL_SECONDS': '30',
 'GOW3_TEXTURE_UPLOAD_BATCH_MB': '128',
 'GOW3_VIBRATION': '200',
 'KZSF_OCCLUSION': '0',
 'SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD': '1'}


def temperature():
    samples = []
    for sensor in Path('/sys/class/hwmon').glob('hwmon*/temp*_input'):
        try:
            samples.append(float(sensor.read_text()) / 1000)
        except (ValueError, OSError):
            continue
    return max(samples, default=None)


def prepare_player(player):
    if player.is_dir():
        return
    bench = ROOT / 'bench'
    scenario = json.loads((bench / 'scenarios/player-gaming.json').read_text())
    source = Path(scenario['snapshot'])
    saves = source / 'savedata'
    for run in sorted((bench / 'runs').glob('*-gaming-player'), reverse=True):
        candidate = run / 'user'
        if all((candidate / name).is_file() for name in ('launcher.json', 'settings.ini')) and any(
                p.is_file() for p in (candidate / 'ps4/savedata').rglob('*')):
            source, saves = candidate, candidate / 'ps4/savedata'
            break
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        stage = Path(tmp) / 'player'
        shutil.copytree(saves, stage / 'ps4/savedata')
        settings = json.loads((source / 'launcher.json').read_text())
        settings.update(game_dir=str(ROOT / 'CUSA00190'), window_size='1280x720', frame_gen='off',
                        res_method='patch', mouse_look=False, check_updates=False, discord_rpc=False)
        (stage / 'launcher.json').write_text(json.dumps(settings))
        ini = (source / 'settings.ini').read_text()
        for key, value in dict(display_mode='borderless', render_resolution='720p', lod_distance='50', fps_limit='30').items():
            pattern = rf'^{key}=.*$'
            entry = f'{key}={value}'
            ini = re.sub(pattern, entry, ini, flags=re.M) if re.search(pattern, ini, re.M) else ini + '\n' + entry + '\n'
        (stage / 'settings.ini').write_text(ini)
        stage.rename(player)


def native_lock_saved(player):
    # CUSA00190 v1.81 KZPP profile v0x170. Four independent saves and the menu
    # getter agree on this field. Only the game's serializer writes profile.dat.
    profile = player / 'ps4/savedata/1/CUSA00190/KZ4/profile.dat'
    try:
        with profile.open('rb') as stream:
            if stream.read(12) != bytes.fromhex('4b5a50507001000070010000'):
                return False
            stream.seek(0x2024d)
            return stream.read(1) == bytes([1])
    except FileNotFoundError:
        return False


def main():
    player = ROOT / 'player-unrecorded'
    prepare_player(player)
    selection = ROOT / 'bench/player-build.sha256'
    build = selection.read_text().strip() if selection.exists() else DEFAULT_BUILD
    if not re.fullmatch('[0-9a-f]{64}', build):
        raise ValueError('Invalid player build identifier')
    runtime = ROOT / 'bench/builds' / build
    if (runtime / 'source.sha256').read_text().strip() != build:
        raise RuntimeError('Installed player build does not match its selection')
    env = dict(os.environ)
    env.update(PLAYER_ENV)
    gpu_cache = ROOT / 'bench/gpu-cache'
    section_base_build = build in ("b8a3d90cfff753738cd547746a633dcec51965da692d7d27c3c48cf73f6bca06", "c0403bfce65ae401bca6135375d6089fc065bde8a7939889249d1060d733c85c", "eab5c12e491c08da1ebc15ebab1670e4351f6dd4a15c478283881e82189a8352")
    if section_base_build:
        env.pop("GOW3_DISJOINT_TIMER_LABEL_WRITE", None)
        env["KZSF_TIMER_LABEL_LEVEL"] = "Section_Base,Section_Rooftops_2"
        if build == "c0403bfce65ae401bca6135375d6089fc065bde8a7939889249d1060d733c85c":
            env["GOW3_GUARDED_COPY_LEVEL"] = "Section_SpaceWeld"
        if build == "eab5c12e491c08da1ebc15ebab1670e4351f6dd4a15c478283881e82189a8352":
            env["KZSF_TIMER_LABEL_LEVEL"] += ",Section_Landing,Section_Streets,Section_Rooftops_1,Section_01,Section_Urban,Section_Prison_Escape,Trains"
            env["GOW3_GUARDED_COPY_LEVEL"] = "Section_SpaceWeld,Section_Wall,Section_Streets,Section_Rooftops_1,Section_Prison_Escape,Trains,Section_Stahl_Base,Section_Growth_Chamber,Section_Childhood"
            env["GOW3_DIRECT_COPY_LEVEL"] = "Section_Wall,Section_Streets,Section_Rooftops_1,Section_Prison_Escape,Trains,Section_Stahl_Base,Section_Growth_Chamber,Section_Childhood"
        # Separately recorded catalogs can assign different shaders to the same permutation.
        gpu_cache = ROOT / 'bench/gpu-cache-generations/section-base-8648'
        gpu_cache.mkdir(parents=True, exist_ok=True)
    env.update(KZSF_USER_DIR=str(player), GOW3_GPU_USER_DIR=str(gpu_cache),
               XDG_CACHE_HOME=str(ROOT / 'bench/cache'), XDG_DATA_HOME=str(ROOT / 'bench/xdg-data'),
               TMPDIR=str(ROOT / 'tmp'), SDL_VIDEODRIVER='x11', GOW3_MANGOHUD='0',
               GOW3_FRAME_STATS='0', MANGOHUD='0')
    for key in ('GOW3_PAD_FILE', 'GOW3_BENCH_FLIGHT', 'GOW3_BENCH_CAMERA', 'GOW3_BENCH_SURVIVAL'):
        env.pop(key, None)
    env.setdefault('GOW3_HDR', '1')
    menu_marker = player / 'native-display-migrated'
    native_display = (ROOT / 'bench/native-display-build.sha256')
    enable_native = section_base_build or (native_display.is_file() and native_display.read_text().strip() == build)
    if enable_native:
        env.update(KZSF_NATIVE_DISPLAY_MENU='1', KZSF_NATIVE_FRAME_PACING='1',
                   KZSF_GUEST_FRAME_DEADLINE='1', GOW3_NATIVE_IMMEDIATE_PRESENT='1')
        if not menu_marker.exists():
            env['KZSF_INIT_NATIVE_LOCK'] = '0' if native_lock_saved(player) else '1'
        ini = player / 'settings.ini'
        contents = ini.read_text()
        updated = re.sub(r'^fps_limit=.*$', 'fps_limit=0', contents, flags=re.M)
        if updated != contents:
            temp = ini.with_suffix('.native-tmp')
            temp.write_text(updated)
            temp.replace(ini)
    process = subprocess.Popen([str(runtime / 'squashfs-root/AppRun'), '--play'], env=env, start_new_session=True)
    try:
        while process.poll() is None:
            value = temperature()
            if value is None or value > 80:
                break
            if enable_native and not menu_marker.exists() and native_lock_saved(player):
                menu_marker.touch()
            time.sleep(1)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
    return process.returncode


if __name__ == '__main__':
    raise SystemExit(main())
