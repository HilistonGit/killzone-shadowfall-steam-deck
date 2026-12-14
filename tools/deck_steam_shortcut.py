"""Append one native Steam shortcut, preserving existing binary entries verbatim.
Run only after Steam has exited. Backups are kept in the Killzone project.
"""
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


def install(path, root):
    data = path.read_bytes()
    parsed, end = parse(data)
    assert end == len(data) and set(parsed) == {'shortcuts'} and data.endswith(b'\10\10')
    entries = parsed['shortcuts']
    exe = '"' + str(root / 'deck-steam-record.sh') + '"'
    name = 'Killzone Shadow Fall (720p + recording)'
    for item in entries.values():
        if item.get('Exe', item.get('exe')) == exe:
            return item['appid']
    appid = zlib.crc32((exe + name).encode()) | 0x80000000
    if any(item['appid'] == appid for item in entries.values()):
        raise ValueError('Shortcut ID collision')
    index = str(max((int(k) for k in entries), default=-1) + 1)
    item = {'appid': appid, 'AppName': name, 'Exe': exe, 'StartDir': '"' + str(root) + '"',
            'icon': '', 'ShortcutPath': '', 'LaunchOptions': '', 'IsHidden': 0,
            'AllowDesktopConfig': 0, 'AllowOverlay': 1, 'OpenVR': 0, 'Devkit': 0,
            'DevkitGameID': '', 'DevkitOverrideAppID': 0, 'LastPlayTime': 0, 'FlatpakAppID': ''}
    blob = b'\0' + index.encode() + b'\0' + b''.join(field(k, v) for k, v in item.items())
    blob += b'\0tags\0\10\10'
    updated = data[:-2] + blob + data[-2:]
    check, end = parse(updated)
    assert end == len(updated)
    assert all(check['shortcuts'][k] == v for k, v in entries.items())
    backup = root / 'bench/steam-backups'
    backup.mkdir(exist_ok=True)
    (backup / ('shortcuts-' + str(time.time_ns()) + '.vdf')).write_bytes(data)
    temporary = path.with_name('shortcuts.killzone.tmp')
    temporary.write_bytes(updated)
    temporary.replace(path)
    return appid


if __name__ == '__main__':
    root = Path('/home/deck/Games/Killzone')
    path = Path.home() / '.local/share/Steam/userdata/72720501/config/shortcuts.vdf'
    # Refuse to race Steam's shutdown write.
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc / 'comm').read_text().strip() == 'steam':
                raise RuntimeError('Exit Steam before editing shortcuts')
        except FileNotFoundError:
            pass
    appid = install(path, root)
    result = {'appid': appid, 'gameid': (appid << 32) | 0x02000000}
    (root / 'bench/steam-shortcut.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
