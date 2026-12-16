import sys
import unittest
import struct
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_recipe_select import dependencies


class Select(unittest.TestCase):
    def test_exact_program_and_metadata(self):
        seed = 0xabcdef03
        stage = seed ^ (11 + 0x9e3779b9 + (seed << 12) + (seed >> 4))
        key = 'g_0x0000000000000001.key'
        meta = f'0x{stage:016x}.meta'
        binary = f'0x{seed:016x}_11.spv'
        data = {key: struct.pack('<IIQ', 5, 0, stage).ljust(1600, b'\0'),
                meta: struct.pack('<IIQQQ', 7, 8, stage, 11, seed),
                binary: bytes.fromhex('03022307'), 'unrelated.meta': b'',
                f'0x{seed:016x}_12.spv': b''}
        self.assertEqual(dependencies(key, data, data.__getitem__), {key, meta, binary})
        for bad in (key, meta, binary):
            with self.assertRaises(ValueError):
                dependencies(key, data, lambda n: b'' if n == bad else data[n])
        del data[binary]
        with self.assertRaises(ValueError):
            dependencies(key, data, data.__getitem__)

    def test_divergent_catalog(self):
        import json, tempfile, zlib
        from deck_recipe_select import transplant, catalog, native_index
        seed = 0xabcdef03
        stage = seed ^ (11 + 0x9e3779b9 + (seed << 12) + (seed >> 4))
        key = 'g_0x0000000000000001.key'
        meta = f'0x{stage:016x}.meta'
        binary = f'0x{seed:016x}_11.spv'
        data = {key: struct.pack('<IIQ',5,0,stage).ljust(1600,b'\0'),
                meta: struct.pack('<IIQQQ',7,8,stage,11,seed), binary: bytes.fromhex('03022307')}

        def write(folder, files):
            folder.mkdir(exist_ok=True)
            rows = []
            for name, raw in files.items():
                (folder/name).write_bytes(raw)
                rows.append(dict(name=name,bytes=len(raw),crc32=zlib.crc32(raw)))
            m = dict(game_serial='test',eboot_sha256='same',pipeline_key_version=5,
                     shader_binary_version=7,coverage='partial',files=rows,pipeline_count=1)
            (folder/'catalog.json').write_text(json.dumps(m))
            (folder/'catalog.index').write_text(native_index(m))

        with tempfile.TemporaryDirectory() as tmp:
            base,source,out = [Path(tmp)/s for s in ('base','src','out')]
            write(base,{'old.key':b'keep',binary:data[binary]})
            write(source,{**data,'unrelated.key':b'skip'})
            _,names = transplant(base,source,[key],out)
            self.assertEqual(set(names),{key,meta})
            self.assertEqual({r['name'] for r in catalog(out)[0]['files']},{key,meta,binary,'old.key'})
            write(base,{binary:b'conflict'})
            with self.assertRaisesRegex(ValueError,'Conflicting stage'):
                transplant(base,source,[key],out)
