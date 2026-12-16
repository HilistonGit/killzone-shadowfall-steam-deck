import unittest,tempfile,struct,sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'scripts'))
from shader_catalog import pack,activate
class Catalog(unittest.TestCase):
 def test_pack_activate_and_reject_wrong_game(self):
  with tempfile.TemporaryDirectory(dir=root/'work') as d:
   d=Path(d);c=d/'cache';g=d/'game';c.mkdir();g.mkdir();(g/'eboot.bin').write_bytes(b'game')
   for n,b in {'profile.bin':b'profile','g_1.key':struct.pack('<I',5),'1.meta':struct.pack('<II',7,8),'1_0.spv':b'spv','driver.bin':b'not portable'}.items():(c/n).write_bytes(b)
   m=pack(c,d/'catalog',g);self.assertEqual(m['pipeline_count'],1);self.assertFalse((d/'catalog/driver.bin').exists())
   env={};self.assertTrue(activate(d/'catalog',g,env));self.assertEqual(env['GOW3_PRECOMPILE'],'1')
   generation=env['KZSF_GPU_CACHE_GENERATION']
   self.assertRegex(generation, r'^[0-9a-f]{64}$')
   for flag in ('GOW3_PAD_FILE','KZSF_BENCH_SEEDED_CACHE'):
    bench={flag:'1','KZSF_GPU_CACHE_GENERATION':'stale'}
    activate(d/'catalog',g,bench)
    self.assertNotIn('KZSF_GPU_CACHE_GENERATION',bench)
   (c/'g_2.key').write_bytes(struct.pack('<I',5))
   pack(c,d/'next',g)
   newer={}
   activate(d/'next',g,newer)
   self.assertNotEqual(generation,newer['KZSF_GPU_CACHE_GENERATION'])
   report=d/'report.json';report.write_text(json.dumps(dict(runs=[dict(run='valid',level='chapter-6',status='captured',gameplay_verified=True),dict(run='wrong-menu',status='failed',gameplay_verified=False)])))
   extended=pack(c,d/'extended',g,collection_report=report)
   self.assertEqual([r['run'] for r in extended['collection']['verified_runs']],['valid'])
   self.assertFalse(extended['collection']['exhaustive'])
   self.assertTrue(activate(d/'extended',g,{}))
   (g/'eboot.bin').write_bytes(b'other')
   with self.assertRaises(ValueError):activate(d/'catalog',g,{})
   with self.assertRaises(ValueError):pack(c,d/'catalog',g)
 def test_missing_catalog_never_claims_ready(self):
  self.assertFalse(activate(root/'work/nonexistent-shader-catalog',root,{}))
if __name__=='__main__':unittest.main()
