"""Packaged first-launch shader recipes. Driver binaries are deliberately excluded."""
import hashlib,json,os,shutil,struct,zlib
from pathlib import Path

def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def native_index(m):
    header=f"KZSF_CATALOG 1 {m['game_serial']} {m['pipeline_key_version']} {m['shader_binary_version']} {m['pipeline_count']} {m['coverage']}\n"
    return header+''.join(f"{r['name']} {r['bytes']} {r['crc32']}\n" for r in m['files'])

def activate(catalog, game, env):
    catalog=Path(catalog);manifest=catalog/'catalog.json'
    if not manifest.is_file():return False
    m=json.loads(manifest.read_text())
    if m.get('schema')!=1 or m.get('eboot_sha256')!=digest(Path(game)/'eboot.bin'):
        raise ValueError('Shader catalog does not match this game executable')
    if (catalog/'catalog.index').read_text()!=native_index(m):
        raise ValueError('Catalog index does not match manifest')
    # Native import verifies the actual GPU shader profile, every blob and index collisions.
    # Numeric permutation IDs can collide across independently built catalogs.
    # Scope only the GPU cache. Seeded benchmark runs own a disposable snapshot
    # and must keep the original layout for recipe collection and matched A/B.
    env.pop('KZSF_GPU_CACHE_GENERATION', None)
    if not env.get('GOW3_PAD_FILE') and env.get('KZSF_BENCH_SEEDED_CACHE') != '1':
        env['KZSF_GPU_CACHE_GENERATION'] = hashlib.sha256(native_index(m).encode()).hexdigest()
    env['GOW3_SHADER_CATALOG_DIR']=str(catalog.resolve())
    env['GOW3_PRECOMPILE']='1'
    env['GOW3_BACKGROUND_WARMUP']='0'
    env.setdefault('GOW3_WARMUP_THREADS','2')
    print(f"Shader catalog: preparing {m['pipeline_count']} supplied recipes before play; coverage={m['coverage']}",flush=True)
    return True

def pack(cache, output, game, serial='CUSA00190', collection_report=None):
    cache=Path(cache);output=Path(output)
    if output.exists():raise ValueError('Refusing to overwrite a catalog')
    files=sorted(p for p in cache.iterdir() if p.name=='profile.bin' or p.suffix in ('.key','.meta','.spv'))
    if not (cache/'profile.bin').is_file():raise ValueError('Missing shader profile')
    keys=[p for p in files if p.suffix=='.key'];metas=[p for p in files if p.suffix=='.meta']
    if not keys or not metas or not any(p.suffix=='.spv' for p in files):raise ValueError('Incomplete recipe cache')
    if any(p.is_symlink() or not p.is_file() or p.stat().st_size>16*1024**2 for p in files):raise ValueError('Invalid recipe blob')
    if sum(p.stat().st_size for p in files)>512*1024**2:raise ValueError('Catalog exceeds import budget')
    key_versions={struct.unpack('<I',p.read_bytes()[:4])[0] for p in keys}
    shader_versions={struct.unpack('<II',p.read_bytes()[:8])[1] for p in metas}
    if len(key_versions)!=1 or len(shader_versions)!=1:raise ValueError('Mixed serialization generations')
    records=[]
    for p in files:
        b=p.read_bytes();records.append(dict(name=p.name,bytes=len(b),crc32=zlib.crc32(b)))
    m=dict(schema=1,game_serial=serial,eboot_sha256=digest(Path(game)/'eboot.bin'),pipeline_key_version=key_versions.pop(),shader_binary_version=shader_versions.pop(),pipeline_count=len(keys),coverage='partial-observed-recipes',files=records)
    if collection_report is not None:
        report = json.loads(Path(collection_report).read_text())
        m['collection'] = dict(report_sha256=digest(collection_report),
            verified_runs=[dict(run=r['run'], level=r.get('level'),
                scene_review=r.get('scene_review'), recipe_delta=r.get('shader-recipe-delta'))
                for r in report['runs'] if (r.get('gameplay_verified') or r.get('scene_review', {}).get('catalog_source_verified')) and r.get('status') == 'captured'],
            exhaustive=False)
    output.mkdir(parents=True)
    for p in files:shutil.copyfile(p,output/p.name)
    (output/'catalog.json').write_text(json.dumps(m,indent=2)+'\n')
    (output/'catalog.index').write_text(native_index(m))
    return m
