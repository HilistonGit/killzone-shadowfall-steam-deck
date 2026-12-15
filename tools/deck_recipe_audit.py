"""Validate captured recipe deltas before preparing a candidate for a separate A/B."""
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile


def audit(catalog, runs):
    manifest = json.loads((catalog / 'catalog.json').read_text())
    known = {f['name'] for f in manifest['files']}
    seen = {}
    evidence = {}
    for folder in runs:
        result = json.loads((folder / 'manifest.json').read_text())
        if result['status'] != 'captured':
            raise ValueError(f'Incomplete capture {folder}')
        for archive in ('snapshot-new.zip', 'extra-shader-recipes.zip'):
            if not (folder / archive).exists():
                continue
            with zipfile.ZipFile(folder / archive) as source:
                for entry in source.infolist():
                    name = entry.filename
                    if name == 'profile.bin':
                        if source.read(entry) != (catalog / name).read_bytes():
                            raise ValueError('Different shader profile')
                        continue
                    if not re.fullmatch(r'[A-Za-z0-9_]+\.(key|meta|spv)', name):
                        raise ValueError(f'Invalid recipe name {name}')
                    if not 4 <= entry.file_size <= 16 * 1024**2:
                        raise ValueError(f'Invalid size {name}')
                    blob = source.read(entry)
                    if name.endswith('.spv') and (blob[:4] != bytes.fromhex('03022307') or len(blob) % 4):
                        raise ValueError(f'Invalid SPIR-V {name}')
                    if name.endswith('.key') and struct.unpack_from('<I', blob)[0] != manifest['pipeline_key_version']:
                        raise ValueError(f'Incompatible key {name}')
                    if name.endswith('.meta') and struct.unpack_from('<I', blob, 4)[0] != manifest['shader_binary_version']:
                        raise ValueError(f'Incompatible metadata {name}')
                    digest = hashlib.sha256(blob).hexdigest()
                    if name in known:
                        if blob != (catalog / name).read_bytes():
                            raise ValueError(f'Conflicting base recipe {name}')
                        continue
                    if seen.setdefault(name, digest) != digest:
                        raise ValueError(f'Conflicting delta {name}')
                    evidence.setdefault(name, []).append(folder.name)
    return dict(new_keys=sum(n.endswith('.key') for n in seen), sha256=seen, captures=evidence)


def candidate_delta(catalog, runs, output):
    """Emit only new files plus the merged index. Test against the exact packaged base."""
    import zlib
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from shader_catalog import native_index
    runs = list(runs)
    report = audit(catalog, runs)
    if not report['new_keys']:
        raise ValueError('No additional pipeline keys')
    m = json.loads((catalog / 'catalog.json').read_text())
    base = native_index(m).encode()
    if (catalog / 'catalog.index').read_text() != base.decode():
        raise ValueError('Base index mismatch')
    additions = {}
    for folder in runs:
        for name in ('snapshot-new.zip', 'extra-shader-recipes.zip'):
            if not (folder / name).is_file():
                continue
            with zipfile.ZipFile(folder / name) as archive:
                for key in archive.namelist():
                    if key not in report['sha256'] or key in additions:
                        continue
                    data = archive.read(key)
                    if hashlib.sha256(data).hexdigest() != report['sha256'][key]:
                        raise ValueError(f'Archive changed: {key}')
                    additions[key] = data
    if additions.keys() != report['sha256'].keys():
        raise ValueError('Incomplete delta')
    m['files'].extend(dict(name=n, bytes=len(b), crc32=zlib.crc32(b)) for n, b in additions.items())
    m['files'].sort(key=lambda row: row['name'])
    if sum(f['bytes'] for f in m['files']) > 512 * 1024**2:
        raise ValueError('Import budget exceeded')
    m['pipeline_count'] += report['new_keys']
    m['survey_delta'] = dict(base_index_sha256=hashlib.sha256(base).hexdigest(),
                             keys_added=report['new_keys'], runs=sorted({n for v in
                             report['captures'].values() for n in v}))
    index = native_index(m).encode()
    output.mkdir(parents=True, exist_ok=False)
    for name, blob in additions.items():
        (output / name).write_bytes(blob)
    (output / 'catalog.json').write_bytes((json.dumps(m, indent=2) + '\n').encode())
    (output / 'catalog.index').write_bytes(index)
    return hashlib.sha256(index).hexdigest()


if __name__ == '__main__':
    import sys
    print(json.dumps(audit(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]), indent=2))
