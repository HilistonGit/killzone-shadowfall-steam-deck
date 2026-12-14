#!/usr/bin/env bash
set -euo pipefail
exec 9>"${XDG_RUNTIME_DIR:?}/killzone-setup.lock"
flock -n 9 || exit 1
dir="$HOME/Applications/Killzone"
app="$dir/Killzone.AppImage"
sha=3b1e2cb78fa7a8f2cbbf8270acf92f14eae11a50b37372283e8b0b8b6e0396a8
url=https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/deck-preview-1/KillzoneShadowFall-Deck-hud-release.AppImage
fail() {
  echo "$1" >&2
  if command -v kdialog >/dev/null; then kdialog --error "$1"; fi
  exit 1
}
mkdir -p "$dir" || fail "Не удалось создать $dir"
valid() { [[ -f "$1" ]] && [[ $(sha256sum < "$1" | cut -d ' ' -f1) == "$sha" ]]; }
if ! valid "$app"; then
  tmp=$(mktemp "$dir/.download.XXXXXXXX") || fail "Проверьте свободное место"
  trap 'rm -f -- "$tmp"' EXIT
  echo "Загрузка Killzone для Steam Deck…"
  curl -fL --proto '=https' --proto-redir '=https' --retry 3 -o "$tmp" "$url" || fail "Ошибка загрузки. Проверьте сеть и свободное место."
  valid "$tmp" || fail "SHA-256 не совпадает. Повторите загрузку."
  chmod 755 "$tmp"
  if [[ -e "$app" ]]; then
    cp -p --backup=numbered -- "$app" "$app.previous"
  fi
  mv -T -- "$tmp" "$app"
  trap - EXIT
fi
chmod u+x "$app"
python3 - "$app" <<'PY' || fail "Setup incomplete. Close Steam and retry. / Закройте Steam и повторите установку."
import json
from pathlib import Path
import struct
import time
import zlib


def parse(data, at=0):
    result = {}
    while True:
        kind = data[at]
        at += 1
        if kind == 8:
            return result, at
        end = data.index(b'\0', at)
        key = data[at:end].decode('utf-8', 'surrogateescape')
        at = end + 1
        if kind == 0:
            value, at = parse(data, at)
        elif kind == 1:
            end = data.index(b'\0', at)
            value = data[at:end].decode('utf-8', 'surrogateescape')
            at = end + 1
        elif kind == 2:
            value = struct.unpack_from('<I', data, at)[0]
            at += 4
        else:
            raise ValueError(f'Unsupported binary VDF type {kind}; original left intact')
        if key in result:
            raise ValueError('Duplicate VDF key')
        result[key] = value


def field(key, value):
    key = key.encode() + b'\0'
    if isinstance(value, str):
        return b'\1' + key + value.encode() + b'\0'
    return b'\2' + key + struct.pack('<I', value)


import os, subprocess, sys, tempfile
home = Path.home()
app = Path(sys.argv[1])
ru = os.getenv('LANG','').startswith('ru')
def msg(en, rus):
    return rus if ru else en

def running():
    return subprocess.run(['pgrep','-u',str(os.getuid()),'-x','steam'], stdout=subprocess.DEVNULL).returncode == 0

def atomic(path, content, original):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    tmp = Path(f.name)
    try:
        if path.is_symlink() or (path.read_bytes() if path.exists() else None) != original:
            raise RuntimeError('File changed during setup: '+str(path))
        if original is not None:
            path.with_name(path.name+'.kzsf-'+str(time.time_ns())+'.bak').write_bytes(original)
        if path.suffix == '.vdf' and running():
            raise RuntimeError('Steam is running')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def configure():
    cfg = Path(os.getenv('KZSF_USER_DIR') or Path(os.getenv('XDG_DATA_HOME') or home/'.local/share')/'kzsf')/'launcher.json'
    if cfg.exists():
        return
    roots = [home/'Games',home/'Downloads',*Path('/run/media').glob(home.name+'/*')]
    found = set()
    for root in roots:
        for folder, dirs, files in os.walk(root):
            p = Path(folder)
            dirs[:] = [d for d in dirs if not d.startswith('.') and d.lower() not in ('steamapps','compatdata')]
            if len(p.relative_to(root).parts)>=4:
                dirs.clear()
            if 'eboot.bin' in files and (p/'localcachepink/lumps').is_dir() and (p/'sce_sys/param.sfo').is_file():
                data=(p/'sce_sys/param.sfo').read_bytes()[:65536]
                if b'CUSA00190\0' in data and b'01.81\0' in data:
                    found.add(p.resolve())
                dirs.clear()
    if len(found)==1:
        cfg.parent.mkdir(parents=True,exist_ok=True)
        atomic(cfg,json.dumps(dict(game_dir=str(found.pop()),window_size='1280x720',check_updates=False,frame_gen='off',res_method='patch')).encode(),None)

def shortcut(path):
    old=path.read_bytes() if path.exists() else None
    data=old if old is not None else b'\0shortcuts\0\10\10'
    parsed,end=parse(data)
    if end!=len(data) or set(parsed)!={'shortcuts'} or not data.endswith(b'\10\10'):
        raise ValueError('Unsupported shortcuts.vdf')
    entries=parsed['shortcuts']
    exe='"'+str(app)+'"'
    name='Killzone Shadow Fall'
    appid=zlib.crc32((exe+name).encode()) | 0x80000000
    for entry in entries.values():
        e={k.lower():v for k,v in entry.items()}
        if e.get('exe','').strip('"')==str(app):
            return
        if e.get('appid')==appid:
            raise ValueError('Steam ID collision')
    index=str(max(map(int,entries),default=-1)+1)
    item=dict(appid=appid,AppName=name,Exe=exe,StartDir='"'+str(app.parent)+'"',icon='',ShortcutPath='',LaunchOptions='--play',IsHidden=0,AllowDesktopConfig=0,AllowOverlay=1,OpenVR=0,Devkit=0,DevkitGameID='',DevkitOverrideAppID=0,LastPlayTime=0,FlatpakAppID='')
    blob=b'\0'+index.encode()+b'\0'+b''.join(field(k,v) for k,v in item.items())+b'\0tags\0\10\10'
    new=data[:-2]+blob+data[-2:]
    check,end=parse(new)
    if end!=len(new) or check['shortcuts']!={**entries,index:{**item,'tags':{}}}:
        raise ValueError('Shortcut validation failed')
    atomic(path,new,old)

accounts={p.name:p for p in (home/'.local/share/Steam/userdata').glob('*') if p.name.isdigit() and p.name!='0' and (p/'config/localconfig.vdf').exists()}
if not accounts:
    sys.exit(msg('Sign in to Steam first, then retry.','Сначала войдите в Steam и повторите установку.'))
key=next(iter(accounts))
if len(accounts)>1:
    pick=subprocess.run(['kdialog','--menu',msg('Steam account ID','Номер аккаунта Steam'),*[v for k in accounts for v in (k,k)]],capture_output=True,text=True)
    key=pick.stdout.strip()
    if key not in accounts:
        sys.exit(0)
configure()
restart=running()
if restart:
    if subprocess.call(['kdialog','--yesno',msg('Save your work and close games. Restart Steam to add Killzone?','Сохраните прогресс и закройте игры. Перезапустить Steam для добавления Killzone?')]):
        sys.exit(0)
    subprocess.Popen(['steam','-shutdown'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(1)
        if not running():
            break
    if running():
        sys.exit('Steam still running. Close it and retry.')
try:
    shortcut(accounts[key]/'config/shortcuts.vdf')
finally:
    if restart and not running():
        subprocess.Popen(['steam','-silent'],start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
subprocess.call(['kdialog','--msgbox',msg('Ready! Gaming Mode → Library → Non-Steam → Killzone Shadow Fall. If prompted, select the folder containing eboot.bin.','Готово! Игровой режим → Библиотека → Сторонние игры → Killzone Shadow Fall. Если откроется лаунчер, укажите папку с eboot.bin.')])
PY
