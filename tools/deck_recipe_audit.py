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


if __name__ == '__main__':
    import sys
    print(json.dumps(audit(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]), indent=2))
