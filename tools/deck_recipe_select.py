"""Select observed graphics keys and their exact stage dependencies for local A/B."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from shader_catalog import native_index


def catalog(path):
    m = json.loads((path / 'catalog.json').read_bytes())
    index = (path / 'catalog.index').read_bytes().replace(b'\r\n', b'\n')
    if native_index(m).encode() != index or len({r['name'] for r in m['files']}) != len(m['files']):
        raise ValueError('Catalog index mismatch')
    return m, hashlib.sha256(index).hexdigest()


def dependencies(key, names, read):
    # CUSA00190 Linux x64, vk_pipeline_serialization.cpp. GraphicsPipelineKey
    # begins with six size_t hashes in SwStage order after two u32 fields.
    raw = read(key)
    if not re.fullmatch(r'g_0x[0-9a-f]{16}\.key', key) or len(raw) != 1600 or raw[:8] != struct.pack('<II', 5, 0):
        raise ValueError('Unsupported graphics key')
    selected = {key}
    stages = set(struct.unpack_from('<6Q', raw, 8)) - {0}
    if not stages:
        raise ValueError('Empty stage list')
    for stage in stages:
        meta = f'0x{stage:016x}.meta'
        data = read(meta)
        if len(data) < 24 or struct.unpack_from('<IIQ', data) != (7, 8, stage):
            raise ValueError('Metadata mismatch')
        idx = struct.unpack_from('<Q', data, 16)[0]
        matches = []
        for name in names:
            if not name.endswith(f'_{idx}.spv') or not re.fullmatch(r'0x[0-9a-f]{16}_\d+\.spv', name):
                continue
            seed = int(name[:18], 16)
            # common/hash.h, u64 overload. Do not infer the original program
            # from a single hash if multiple modules could have produced it.
            if (seed ^ (idx + 0x9e3779b9 + (seed << 12) + (seed >> 4))) % (1 << 64) == stage:
                matches.append(name)
        if len(matches) != 1 or struct.pack('<Q', int(matches[0][:18], 16)) not in data[24:]:
            raise ValueError('Missing or ambiguous program')
        binary = read(matches[0])
        if binary[:4] != bytes.fromhex('03022307') or len(binary) % 4:
            raise ValueError('Bad SPIR-V')
        selected.update((meta, matches[0]))
    return selected


def select(base, parent, sources, output):
    m, parent_id = catalog(parent)
    old = {r['name']: r for r in m['files']}
    original, _ = catalog(base)
    original_names = {r['name'] for r in original['files']}
    if any(old.get(r['name']) != r for r in original['files']):
        raise ValueError('Parent does not extend supplied base')
    extra, provenance = {}, {}
    for folder, key in sources:
        child, digest = catalog(folder)
        files = {r['name']: r for r in child['files']}
        if any(files.get(n) != v for n, v in old.items()) or any(
                child[k] != m[k] for k in ('game_serial', 'eboot_sha256', 'pipeline_key_version',
                                          'shader_binary_version', 'coverage')):
            raise ValueError('Wrong parent')
        def read(name):
            root = base if name in original_names else parent if name in old else folder
            raw = (root / name).read_bytes()
            if len(raw) != files[name]['bytes'] or zlib.crc32(raw) != files[name]['crc32']:
                raise ValueError('Changed recipe')
            return raw
        if key in old:
            raise ValueError('Key already supplied')
        for name in sorted(dependencies(key, files, read) - old.keys()):
            data = read(name)
            if extra.setdefault(name, data) != data:
                raise ValueError('Conflicting selected recipes')
        provenance[key] = digest
    if not provenance or sum(r['bytes'] for r in m['files']) + sum(map(len, extra.values())) > 512*1024**2:
        raise ValueError('Invalid import size')
    m.pop('survey_delta', None)
    m['selected_delta'] = dict(parent=parent_id, sources=provenance)
    m['files'].extend(dict(name=n, bytes=len(b), crc32=zlib.crc32(b)) for n, b in extra.items())
    m['files'].sort(key=lambda row: row['name'])
    m['pipeline_count'] += len(provenance)
    output.mkdir(exist_ok=False)
    for n, data in extra.items():
        (output / n).write_bytes(data)
    for n in old.keys() - original_names:
        if not re.fullmatch(r'[A-Za-z0-9_]+\.(key|meta|spv)', n):
            raise ValueError('Unsafe parent file')
        data = (parent / n).read_bytes()
        if len(data) != old[n]['bytes'] or zlib.crc32(data) != old[n]['crc32']:
            raise ValueError('Changed parent')
        (output / n).write_bytes(data)
    (output / 'catalog.json').write_bytes(json.dumps(m, indent=2).encode())
    (output / 'catalog.index').write_bytes(native_index(m).encode())
    return catalog(output)[1], sorted(extra)


def transplant(base, source, keys, output):
    """Build a minimal delta when source and target diverged. Never replace base files."""
    m, parent_id = catalog(base)
    child, digest = catalog(source)
    if any(m[k] != child[k] for k in ('game_serial', 'eboot_sha256', 'pipeline_key_version',
                                      'shader_binary_version', 'coverage')):
        raise ValueError('Incompatible catalogs')
    old = {r['name']: r for r in m['files']}
    available = {r['name']: r for r in child['files']}
    data = {}
    def read(name):
        if name in old and available.get(name) != old[name]:
            raise ValueError('Conflicting stage')
        folder = base if name in old else source
        if Path(name).name != name or (folder/name).is_symlink():
            raise ValueError('Unsafe dependency')
        raw = (folder/name).read_bytes()
        if len(raw) != available[name]['bytes'] or zlib.crc32(raw) != available[name]['crc32']:
            raise ValueError('Invalid dependency')
        return raw
    keys = list(keys)
    if not keys or len(set(keys)) != len(keys) or set(keys) & old.keys():
        raise ValueError('Expected distinct new keys')
    for key in keys:
        for name in dependencies(key, available, read) - old.keys():
            data[name] = read(name)
    for key in keys:
        dependencies(key, old.keys() | data.keys(), read)
    if sum(r['bytes'] for r in m['files']) + sum(map(len,data.values())) > 512*1024**2:
        raise ValueError('Import too large')
    m.pop('survey_delta', None)
    m['selected_delta'] = dict(parent=parent_id, sources=dict.fromkeys(keys, digest))
    m['files'].extend(available[name] for name in data)
    m['files'].sort(key=lambda row: row['name'])
    m['pipeline_count'] += len(keys)
    output.mkdir(exist_ok=False)
    for name, raw in data.items():
        (output/name).write_bytes(raw)
    (output/'catalog.json').write_bytes((json.dumps(m, indent=2)+'\n').encode())
    (output/'catalog.index').write_bytes(native_index(m).encode())
    return catalog(output)[1], sorted(data)
