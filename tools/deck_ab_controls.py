"""Validate matched campaign experiments before interpreting timing results."""
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from deck_grounded_report import require_observed_section
from deck_train_phase import review_train_phase

CASES = {
    '0703': ('Section_Industrial', ('GOW3_RETAIN_DESCENT_LEVEL', 'GOW3_RETAIN_TRIPLET_LEVEL'), '000'),
    '0202': ('Section_01', ('GOW3_RETAIN_DESCENT_LEVEL',), '100'),
    '0402': ('Trains', ('GOW3_PREPARE_PAIR_LEVEL',), '000'),
    '1001': ('Section_01', ('GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL',
                            'KZSF_TIMER_LABEL_LEVEL'), '111'),
    '0101': ('Section_Childhood', ('GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'), '111'),
    '0502': ('Section_Urban', ('KZSF_TIMER_LABEL_LEVEL',), '100'),
    '0704': ('Section_Maintenance', ('GOW3_BORROW32_LEVEL',), '000'),
}


CATALOG_CASES = {
    '0203': ('Section_01', (), '100'),
    '0603': ('Section_Rooftops_2', (), '100'),
    '0604': ('Section_Streets', (), '000'),
    '0703': ('Section_Industrial', ('GOW3_BORROW32_LEVEL',), '000'),
    '0704': CASES['0704'],
    '0905': ('Section_Stahl_Base', (), '000'),
}
CATALOGS = (
    ('bc35bdec4d39b36542a2f4a091836fae9a68322c8e8c55824b745b32d3b21443', 8841),
    ('3a89ac47bbb7500bdfc7a65b28453eeee0bfbfa98d6930f1023ac39fa46dba9a', 8843),
)


def check_catalog(env, log, candidate, card=None):
    digest, count = CATALOGS[int(candidate)]
    if card == '0203':
        digest, count = ('4aab3ce9fa0e665d4b403c80bb915230be8b78e93e7a23be639873b4383046d9', 8684) if candidate else ('83fc788efe56ea83a02b9dd9e3ffda9d2bfa71494b0cc186d5dd163353580567', 8683)
    if card == 'residual-0704':
        digest, count = ('83fc788efe56ea83a02b9dd9e3ffda9d2bfa71494b0cc186d5dd163353580567', 8683) if candidate else ('9a5bb589f0d910eb3abdf6f461ed9ab5dab91b061561a016385bc7876dc06858', 8682)
    if card == 'warm-0704':
        digest, count = ('8176efaaf259c38b519ab6b711c4264767388502116959b9e0c6485b84a35dfb', 8847) if candidate else CATALOGS[1]
    if card == 'warm-0703' and candidate:
        digest, count = '85aafcba6a115685b99d5bff141289a0b22b645b8afe73e6b881dbbdcc023d0c', 8845
    if card == '0604':
        if not candidate:
            raise ValueError('Streets control must use the embedded catalog')
        digest, count = 'a9c3ba455c976de22d1257287a1fa34f422afce1c871551c5b630a94fa6d74bc', 8682
    if card == '0603':
        if not candidate:
            raise ValueError('Rooftop baseline must use the embedded catalog')
        digest, count = '1b94de137aec1cc6f485f4e9be018d588cb121ad649e702dcc0315ba09c9a6fc', 8675
    if card == '0905' and candidate:
        digest, count = 'e1780f3b68b8adce17e51ab339636dcca2d6bbf4aa70f694799d9462d6b09baa', 8842
    location = env.get('KZSF_SHADER_CATALOG_DIR', '')
    if location.split('/')[-2:] != ['shader-catalogs', digest]:
        raise ValueError('Wrong catalog path')
    check_import(log, count)


def check_import(log, count):
    prepared = re.findall(r'^Shader catalog: preparing (\d+) supplied recipes ', log, re.M)
    accepted = re.findall(r'^Shader catalog: accepted (\d+) pipeline recipes, imported \d+ blobs;', log, re.M)
    if ('Shader catalog: NOT prepared' in log or
            prepared != [str(count)] or accepted != prepared):
        raise ValueError('Wrong catalog path or incomplete startup import')


def check_embedded(m, log, build, count):
    if not m.get('flight_verified'):
        raise ValueError('Missing verified flight')
    check_packaged_catalog(m, log, build, count)


def check_packaged_catalog(m, log, build, count):
    if (not re.fullmatch('[a-f0-9]{64}', build) or m['build_sha256'] != build
            or type(count) is not int or count < 1
            or any(k in m['overrides'] for k in ('KZSF_SHADER_CATALOG_DIR','GOW3_SHADER_CATALOG_DIR'))):
        raise ValueError('Expected exact packaged catalog build')
    check_import(log, count)


RETENTION = {
    'growth-0305': ('Section_Growth_Chamber', 'the_cassandra', 51),
    'growth-0306': ('Section_Growth_Chamber', 'the_cassandra', 100),
    'wall-0501': ('Section_Wall', 'across_the_wall', 181),
}


ELEVATOR_LAYOUT = 'h:16:12,d:16:8,h:24:4,d:24:4'


def case(card, catalog):
    if card == 'pool-0302' and not catalog:
        return 'section_new_elevator', ('GOW3_STAGING_RESERVE_LAYOUT',), '000'
    if card == 'wallage-0501' and not catalog:
        return 'Section_Wall', ('GOW3_WALL_REUSE_LEVEL',), '111'
    if card in RETENTION and not catalog:
        return RETENTION[card][0], ('GOW3_RETAIN_COMPACT_LEVEL', 'GOW3_RETAIN_TRIPLET_LEVEL'), '111'
    if card == 'compact-0202' and not catalog:
        return 'Section_01', ('GOW3_RETAIN_COMPACT_LEVEL',), '100'
    if card == 'ring-1001' and not catalog:
        return 'Section_01', ('GOW3_EPILOGUE_RING',), '111'
    if card == 'copy-0603' and not catalog:
        return 'Section_Rooftops_2', ('GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'), '111'
    if card in ('backing-0401','backing-0701') and not catalog:
        return ('Courtyard' if card.endswith('0401') else 'Section_SpaceWeld',
                ('GOW3_STREAM_BACKING_LEVEL',), '111')
    if card in ('timerpage-0401','timerpage-0701') and not catalog:
        return ('Courtyard' if card.endswith('0401') else 'Section_SpaceWeld',
                ('KZSF_ISOLATE_TIMER_PAGE',), '111')
    if card == 'escape-0602' and not catalog:
        return 'Section_Rooftops_1', ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'), '111'
    if card == 'ridge-0602' and not catalog:
        return 'Section_Rooftops_1', ('GOW3_RETAIN_DESCENT_LEVEL',), '000'
    if card == 'courtyard-0401' and not catalog:
        return 'Courtyard', ('GOW3_RETAIN_DESCENT_LEVEL',), '111'
    if card in ('reuse-0704','clean-0704') and not catalog:
        return 'Section_Maintenance', ('GOW3_RETAIN_TRIPLET_LEVEL','GOW3_BORROW32_LEVEL'), '000'
    if card == 'triplet-0704' and not catalog:
        return 'Section_Maintenance', ('GOW3_RETAIN_TRIPLET_LEVEL',), '000'
    if card == 'spare-0102' and not catalog:
        return 'Section_Exchange', ('GOW3_EXCHANGE_PAIR_LEVEL',), '000'
    if card == 'bundle-0701' and not catalog:
        return 'Section_SpaceWeld', (), '111'
    if card == 'bundle-0604' and not catalog:
        return 'Section_Streets', (), '000'
    if card == 'exchange-0102' and not catalog:
        return 'Section_Exchange', ('GOW3_RETAIN_EXCHANGE_RING',), '000'
    if card == 'prologue-0102' and not catalog:
        return 'Section_Exchange', (), '000'
    if card == 'stream-0402' and not catalog:
        return 'Trains', ('GOW3_RETAIN_TRAIN_STREAM',), '111'
    if card == 'space-0701' and not catalog:
        return 'Section_SpaceWeld', ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'), '111'
    if card == 'final-0402' and not catalog:
        return 'Trains', ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL',
                          'GOW3_DIRECT_COPY_LEVEL','GOW3_PREPARE_PAIR_LEVEL'), '111'
    if card in ('copy-0402', 'combined-0402') and not catalog:
        return 'Trains', ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'), '111'
    if card == 'timer-0402' and not catalog:
        return 'Trains', ('KZSF_TIMER_LABEL_LEVEL',), '100'
    if card in ('shaft-0703', 'upper-0703') and not catalog:
        return CASES['0703']
    return (CATALOG_CASES if catalog else CASES)[card]


def controls(m, card, candidate, catalog=False, *, embedded=False):
    section, switches, _ = case(card, catalog)
    value = '1' if card in ('ring-1001','timerpage-0401','timerpage-0701') else section
    if card == 'pool-0302':
        value = ELEVATOR_LAYOUT
    # case() already validated the full test name. Its final component is CCNN.
    card = card.rsplit('-',1)[-1]
    if not re.fullmatch(r'[0-9]{4}',card):
        raise ValueError('Missing chapter/checkpoint suffix')
    env = m['overrides'].copy()
    route = m['route']
    if (m['status'] != 'captured' or m['interactive'] or m['frame_generation']
            or m['resolution'] != '720p' or route['settings']['lod_distance'] != '50'
            or m['temperature_limit_c'] != 80 or not m['power_state_stable']
            or env.get('KZSF_NATIVE_FRAME_PACING') != '1' or env.get('KZSF_INIT_NATIVE_LOCK') != '1'
            or env.get('GOW3_BENCH_SURVIVAL') != '1' or m['cache_state'] != 'seeded'
            or sorted(m['level_asset_identity']) != sorted(route['expected_asset_levels'])
            or (route['requested_chapter'], route['requested_checkpoint']) !=
               (int(card[:2]), int(card[2:]))):
        raise ValueError('Invalid conditions')
    if catalog:
        if not embedded:
            env.pop('KZSF_SHADER_CATALOG_DIR')
        candidate = False
    for key in switches:
        if env.pop(key, None) != (value if candidate else None):
            raise ValueError(f'Unexpected {key}')
    return env, {key: m[key] for key in (
        'build_sha256', 'runtime_probe_sha256', 'runtime_gpu_sha256', 'snapshot_sha256',
        'cache_seed', 'profile', 'renderdoc_layer', 'hz', 'route', 'warmup_s', 'duration_s',
        'gpu_clock_policy', 'capture_tool_sha256')}


def exchange_spares(log, candidate):
    starts = re.findall(r'^Exchange spare: start type=([01]) frame=(\d+)$',log,re.M)
    claims = re.findall(r'^Exchange spare: claim type=([01]) frame=(\d+) size=(\d+) remaining=(\d+)$',log,re.M)
    if log.count('Exchange spare:') != len(starts)+len(claims):
        raise ValueError('Malformed spare trace')
    if not candidate:
        if starts or claims:
            raise ValueError('Unexpected spare')
        return
    if len(starts)!=2 or [k for k,t in starts]!=['1','0'] or int(starts[1][1])-int(starts[0][1])!=30:
        raise ValueError('Expected staggered host and device preparation')
    by_type=dict(starts)
    if len(claims)!=2 or {k for k,*_ in claims}!={'0','1'}:
        raise ValueError('Missing paired claims')
    for k,t,size,left in claims:
        if int(t)<=int(by_type[k]) or size!='22374400' or left!='0':
            raise ValueError('Unexpected or incomplete spare claim')


def check_clean_window(events):
    shots = [x for x in events if x.get('action') == 'screenshot']
    if [x['index'] for x in shots] != [0,1,2,3]:
        raise ValueError('Missing Maintenance screenshot proof')
    for shot, expected in zip(shots, (10,15,47,56)):
        duration = (shot['end_monotonic_ns'] - shot['begin_monotonic_ns']) / 1e9
        start = shot['elapsed_s']
        if not (0 < duration and expected - 0.1 <= start <= expected + 1 and
                (start + duration < 17 or start > 45)):
            raise ValueError('Screenshot overlaps Maintenance comparison or arrived late')


def check_backing(env, log, candidate):
    if any(key in env for key in ('KZSF_ISOLATE_TIMER_PAGE','KZSF_TRACE_TIMER_PAGE',
                                   'GOW3_DISJOINT_TIMER_LABEL_WRITE','GOW3_COPY_DISJOINT_SOURCE')):
        raise ValueError('Competing copy or timer override')
    totals = [int(x) for x in re.findall(r'StreamBacking: ([0-9]+) KiB cumulative', log)]
    if bool(totals) != candidate or any(n <= 0 for n in totals) or log.count('StreamBacking:') != len(totals):
        raise ValueError('Missing or unexpected CPU backing activity')
    return max(totals, default=0)


def check_wall_age(env, log, candidate):
    expected = '2900' if candidate else '1300'
    fixed = {'GOW3_RETAIN_TRIPLET_LEVEL','GOW3_RETAIN_COMPACT_LEVEL'}
    if ({k for k in env if k.startswith('GOW3_RETAIN_')} != fixed
            or any(env[k] != 'Section_Wall' for k in fixed)
            or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
            or env.get('KZSF_COURTYARD_PROFILE') != 'auto'):
        raise ValueError('Wall baseline differs')
    ages = re.findall(r'^Staging descent: frame=(\d+) size32=\d size64=\d ring=\d+ age=(\d+)$',log,re.M)
    if any({age for tick,age in ages if lo <= int(tick) <= hi} != {expected}
           for lo,hi in ((6000,6900),(7200,8100))):
        raise ValueError('Missing or inconsistent Wall retention age')


def check_train_stream(env, log, candidate):
    fixed = ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL',
             'GOW3_PREPARE_PAIR_LEVEL')
    if (any(env.get(key) != 'Trains' for key in fixed)
            or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
            or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
            or any(key.startswith('GOW3_RETAIN_') for key in env)
            or 'GOW3_DISJOINT_TIMER_LABEL_WRITE' in env):
        raise ValueError('Unexpected Trains stream controls')
    if ('Staging train stream:' in log) != candidate:
        raise ValueError('Missing or unexpected Trains retention trace')


def validate(folder, card, candidate, *, embedded=None):
    catalog = card.startswith('catalog-')
    card = card.removeprefix('catalog-')
    if embedded is not None and not catalog:
        raise ValueError('Expected a catalog case')
    section, _, expected = case(card, catalog)
    m = json.loads((folder/'manifest.json').read_bytes())
    if catalog:
        log = (folder/'catalog-startup.log').read_text()
        if embedded is None:
            check_catalog(m['overrides'], log, candidate, card)
        else:
            check_embedded(m, log, *embedded)
        if not m.get('flight_verified'):
            raise ValueError('Missing catalog flight evidence')
    config = controls(m, card, candidate, catalog, embedded=embedded is not None)
    if hashlib.sha256((folder/'frames.csv').read_bytes()).hexdigest() != m['frames_sha256']:
        raise ValueError('MangoHud digest mismatch')
    temps = [json.loads(s)['max_sensor_c'] for s in (folder/'thermal.jsonl').read_text().splitlines() if s]
    if not temps or not all(math.isfinite(v) and 0 < v < 80 for v in temps):
        raise ValueError('Missing or unsafe thermal history')
    require_observed_section(folder, section)
    events = json.loads((folder/'section-events.json').read_bytes())
    flags = {''.join(hit.groups()) for e in events if (hit := re.search(
        rf'SectionProfile: name={section} timer_labels=(\d) guarded_copy=(\d) direct_copy=(\d)', e['event']))}
    if card == 'copy-0603':
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2', 8674)
        if (m['level_asset_identity'] != ['escape'] or m['duration_s'] != 100
                or not m.get('flight_verified') or config[0].get('KZSF_COURTYARD_PROFILE') != 'auto'
                or any(k in config[0] for k in ('GOW3_DISJOINT_TIMER_LABEL_WRITE',
                    'GOW3_COPY_DISJOINT_SOURCE','KZSF_TIMER_LABEL_LEVEL','GOW3_CONSTANT_LABEL_WRITER_ONLY'))):
            raise ValueError('Wrong Rooftops copy controls')
    if card in ('timerpage-0401','timerpage-0701','backing-0401','backing-0701'):
        backing = card.startswith('backing-')
        digest = ('315882ac8aa3a32d5318dac7871b3f79b047eb58d240ebe0a20eb54c472d55c8' if backing else
                  'baca58a19da78899ab696fe4ff977b1bba4e3bd59fb8ecf11c33a67a28eb6431')
        # SpaceWeld uses the original cinematic without a benchmark camera.
        # Both routes are pinned by SHA below. Courtyard also requires flight proof.
        if card.endswith('0701') and ('GOW3_BENCH_FLIGHT' in m['overrides'] or 'flight_verified' in m):
            raise ValueError('Unexpected flight in SpaceWeld cinematic')
        check_packaged_catalog(m, (folder/'catalog-startup.log').read_text(), digest, 8683)
        if backing:
            check_backing(config[0], (folder/'capture-game.log').read_text(errors='replace'), candidate)
        else:
            from deck_timer_page import pages
            pages((folder/'timer-page.log').read_text(),candidate)
        env = config[0]
        courtyard = card.endswith('0401')
        asset, seconds = ('terrorist_attack',197) if courtyard else ('the_spire',178)
        if (m['level_asset_identity'] != [asset] or m['duration_s'] != seconds
                or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
                or env.get('GOW3_SPLIT_FRAME_LABELS') != '1'
                or (not backing and env.get('KZSF_TRACE_TIMER_PAGE') != '1')
                or any(env.get(k) != (None if courtyard else section) for k in
                       ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL'))
                or flags != {'111'} or (courtyard and not m.get('flight_verified'))):
            raise ValueError('Streaming test conditions changed')
        signature = ('79b91f3c98d712a5a9a5087b63af1a76f7683dbf96ad77f3b97936441377f3ba'
                     if courtyard else '02c06ced74d69ffb89c0552d012d5b96eecddab80dcff15b8ffee639ab7aa8ac')
        if hashlib.sha256(json.dumps(m['route'],sort_keys=True).encode()).hexdigest()!=signature:
            raise ValueError('Changed streaming route')
        series = json.loads((folder/'native-pacing-series.json').read_bytes())
        samples = [v['state'] for v in series if 110 <= v['elapsed_s'] <= 174]
        if len(samples) < 11 or any(t.get('profile_lock') != 1 or t.get('engine_target_fps') != 30
                                    for t in samples):
            raise ValueError('Missing streaming pacing')
    if card == 'escape-0602':
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2', 8674)
        env = config[0]
        if (m['level_asset_identity'] != ['escape'] or m['duration_s'] != 73
                or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
                or 'GOW3_DISJOINT_TIMER_LABEL_WRITE' in env
                or any(k.startswith('GOW3_RETAIN_') for k in env)
                or flags != ({'111'} if candidate else {'000'})):
            raise ValueError('Wrong Escape copy controls')
    if card in ('courtyard-0401','ridge-0602'):
        asset, duration = ('escape',73) if card == 'ridge-0602' else ('terrorist_attack',197)
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2', 8674)
        env = config[0]
        if (m['level_asset_identity'] != [asset] or m['duration_s'] != duration
                or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
                or any(k.startswith('GOW3_RETAIN_') for k in env)):
            raise ValueError('Wrong retention controls')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if ('Staging descent:' in log) != candidate:
            raise ValueError('Wrong staging retention activity')
    if card in ('triplet-0704','reuse-0704','clean-0704'):
        if card == 'clean-0704':
            check_embedded(m, (folder/'catalog-startup.log').read_text(),
                           '315882ac8aa3a32d5318dac7871b3f79b047eb58d240ebe0a20eb54c472d55c8', 8683)
            route_digest = hashlib.sha256(json.dumps(m['route'],sort_keys=True).encode()).hexdigest()
            if route_digest != '24101b0734c9b41f3cd9762e39d95dbfdeb574bdff783aee7f80bb254e2c9a13':
                raise ValueError('Maintenance flight or screenshot schedule changed')
            check_clean_window(json.loads((folder/'events.json').read_bytes()))
        else:
            check_embedded(m, (folder/'catalog-startup.log').read_text(),
                           '7551f4c18fa371d28f5c2fb6dda4c1e697af5eca86ee354566e6539590186f62', 8678)
        env = config[0]
        if (m['level_asset_identity'] != ['the_spire'] or m['duration_s'] != 58
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1' or 'GOW3_BORROW32_LEVEL' in env
                or any(k.startswith('GOW3_RETAIN_') for k in env)):
            raise ValueError('Wrong Maintenance triplet controls')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if ('Staging retain24:' in log) != candidate or ('Maintenance borrow:' in log) != (candidate and card in ('reuse-0704','clean-0704')):
            raise ValueError('Wrong Maintenance staging activity')
    if card == 'spare-0102':
        check_embedded(m,(folder/'catalog-startup.log').read_text(),'ff9e575883c322e13baba2ccc38cb35e5ec8740acbdf9e545018e9e8485f3fe1',8683)
        env = config[0]
        if (m['duration_s'] != 210 or m['level_asset_identity'] != ['prologue']
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
                or any(k.startswith('GOW3_RETAIN_') or 'CATALOG' in k for k in env)):
            raise ValueError('Changed Exchange setup')
        exchange_spares((folder/'capture-game.log').read_text(errors='replace'),candidate)
    if card == 'bundle-0701':
        env = config[0]
        path = env.pop('KZSF_SHADER_CATALOG_DIR', None)
        expected = '/home/deck/Games/Killzone/bench/shader-catalogs/f13da1af418a843b1501f196fa5e4b355b5144a6bcac70f1823ce25d3dbede48'
        if (m['build_sha256'] != 'ff9e575883c322e13baba2ccc38cb35e5ec8740acbdf9e545018e9e8485f3fe1' or
                m['duration_s'] != 178 or m['level_asset_identity'] != ['the_spire'] or
                hashlib.sha256(json.dumps(m['route'],sort_keys=True).encode()).hexdigest()!=
                '02c06ced74d69ffb89c0552d012d5b96eecddab80dcff15b8ffee639ab7aa8ac' or
                'KZSF_ISOLATE_TIMER_PAGE' in env or 'GOW3_SHADER_CATALOG_DIR' in env or
                any(env.get(k)!=section for k in ('KZSF_TIMER_LABEL_LEVEL','GOW3_GUARDED_COPY_LEVEL','GOW3_DIRECT_COPY_LEVEL')) or
                path != (expected if candidate else None)):
            raise ValueError('Wrong SpaceWeld bundle controls')
        log = (folder/'catalog-startup.log').read_text()
        if candidate:
            check_import(log,8690)
        else:
            check_embedded(m,log,'ff9e575883c322e13baba2ccc38cb35e5ec8740acbdf9e545018e9e8485f3fe1',8683)
        series = json.loads((folder/'native-pacing-series.json').read_bytes())
        samples = [v['state'] for v in series if 110 <= v['elapsed_s'] <= 174]
        if len(samples) < 11 or any(t.get('profile_lock') != 1 or t.get('engine_target_fps') != 30
                                    for t in samples):
            raise ValueError('Missing SpaceWeld bundle pacing')
    if card == 'bundle-0604':
        env = config[0]
        path = env.pop('KZSF_SHADER_CATALOG_DIR', None)
        expected = '/home/deck/Games/Killzone/bench/shader-catalogs/76c0f542f33f5edb6d9440276ac8f85c22009f461aa3ec0e6f9b748c3976ea65'
        if (m['build_sha256'] != 'ff9e575883c322e13baba2ccc38cb35e5ec8740acbdf9e545018e9e8485f3fe1' or not m.get('flight_verified') or
                m['duration_s'] != 63 or m['level_asset_identity'] != ['escape'] or
                'GOW3_SHADER_CATALOG_DIR' in env or path != (expected if candidate else None)):
            raise ValueError('Wrong Streets bundle controls')
        log = (folder/'catalog-startup.log').read_text()
        if candidate:
            check_import(log,8688)
        else:
            check_embedded(m,log,'ff9e575883c322e13baba2ccc38cb35e5ec8740acbdf9e545018e9e8485f3fe1',8683)
    if card == 'exchange-0102':
        env = config[0]
        if (m['build_sha256'] != '8a3b3375dcebdb40312e0d032ce18bb28a3d1d1eaf6e6b8380eb9c307c05df04'
                or m['duration_s'] != 210 or m['level_asset_identity'] != ['prologue']
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
                or any(k.startswith('GOW3_RETAIN_') or 'CATALOG' in k for k in env)):
            raise ValueError('Wrong Exchange ring controls')
        check_import((folder/'catalog-startup.log').read_text(), 8681)
        log = (folder/'capture-game.log').read_text(errors='replace')
        if ('Staging exchange:' in log) != candidate or 'Staging retain24:' in log:
            raise ValueError('Unexpected Exchange ring activity')
    if card == 'prologue-0102':
        env = config[0]
        path = env.pop('KZSF_SHADER_CATALOG_DIR', None)
        expected_path = '/home/deck/Games/Killzone/bench/shader-catalogs/945eae2868f7341bce6e7ceef73356e5a249b0c1713fda4258eb41c94e9940ce'
        if (path != (expected_path if candidate else None) or 'GOW3_SHADER_CATALOG_DIR' in env
                or m['duration_s'] != 210 or m['level_asset_identity'] != ['prologue']
                or m['build_sha256'] != '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2'):
            raise ValueError('Wrong Exchange catalog or scene')
        check_import((folder/'catalog-startup.log').read_text(), 8677 if candidate else 8674)
    if card == 'space-0701':
        check_import((folder/'catalog-startup.log').read_text(), 8674)
        env = config[0]
        if (m['build_sha256'] != '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2'
                or m['level_asset_identity'] != ['the_spire'] or m['duration_s'] != 178
                or any(k in env for k in ('GOW3_DISJOINT_TIMER_LABEL_WRITE',
                                           'KZSF_SHADER_CATALOG_DIR','GOW3_SHADER_CATALOG_DIR'))):
            raise ValueError('Unexpected SpaceWeld controls')
        series = json.loads((folder/'native-pacing-series.json').read_bytes())
        samples = [v['state'] for v in series if 110 <= v['elapsed_s'] <= 174]
        if len(samples) < 11 or any(t.get('profile_lock') != 1 or t.get('engine_target_fps') != 30
                                    for t in samples):
            raise ValueError('Missing SpaceWeld gameplay pacing')
    if card == 'pool-0302':
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       '315882ac8aa3a32d5318dac7871b3f79b047eb58d240ebe0a20eb54c472d55c8', 8683)
        if (m['level_asset_identity'] != ['the_cassandra'] or m['duration_s'] != 53
                or m['route']['screenshots_s'] != [2,10,14,32,49]
                or config[0].get('KZSF_COURTYARD_PROFILE') != 'auto'
                or config[0].get('GOW3_TRACE_STAGING_MISSES') != '1'):
            raise ValueError('Wrong elevator reserve comparison')
    if card == 'wallage-0501':
        check_embedded(m, (folder/'catalog-startup.log').read_text(), '21976a9d96b80fc601bea9d79ed731c268bb0c31bbaa0aaa34c4be9c0abe27c2', 8683)
        if m['level_asset_identity'] != ['across_the_wall'] or m['duration_s'] != 181:
            raise ValueError('Wrong Wall scene')
        check_wall_age(config[0], (folder/'capture-game.log').read_text(errors='replace'), candidate)
    if card in RETENTION:
        _, asset, duration = RETENTION[card]
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       'c5eb647dd53a7b9f47999af7448cd09d1bdd9f7e5e9aec192f0c151f3975745e', 8674)
        env = config[0]
        if (m['level_asset_identity'] != [asset] or m['duration_s'] != duration
                or env.get('KZSF_COURTYARD_PROFILE') != 'auto'
                or env.get('GOW3_TRACE_STAGING_MISSES') != '1'
                or any(k.startswith('GOW3_RETAIN_') for k in env)):
            raise ValueError('Unexpected retention experiment')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if ('Staging descent:' in log) != candidate or (not candidate and 'Staging retain24:' in log):
            raise ValueError('Unexpected retention activity')
    baseline = expected if catalog or card in ('stream-0402','courtyard-0401','wallage-0501','timerpage-0401','timerpage-0701','backing-0401','backing-0701','bundle-0701') or card in RETENTION or card in ('ring-1001','compact-0202') else ('100' if card in ('0202', '1001','copy-0603') else '000')
    if flags != {expected if candidate else baseline}:
        raise ValueError(f'Unexpected section flags {flags}')
    # Section_01 is shared with Forest. Require independent epilogue evidence.
    if card == '1001' and (m['level_asset_identity'] != ['epilogue'] or not m.get('flight_verified')):
        raise ValueError('Missing epilogue flight evidence')
    if card in ('ring-1001','compact-0202','combined-0402'):
        check_embedded(m, (folder/'catalog-startup.log').read_text(),
                       'c124df1c63824a8cb1a4616a4eeaca254530cd4ff2482da29a10b21fb25a9404', 8670)
        if 'GOW3_EPILOGUE_COPY' in m['overrides'] or m['overrides'].get('KZSF_COURTYARD_PROFILE') != 'auto':
            raise ValueError('Expected packaged default episode detection')
    if card == 'ring-1001':
        from deck_auto_profiles import check_scope
        check_scope(events, (folder/'capture-errors.log').read_text(errors='replace'), True)
        if (m['level_asset_identity'] != ['epilogue'] or
                ('Staging epilogue:' in (folder/'capture-game.log').read_text(errors='replace')) != candidate):
            raise ValueError('Unexpected epilogue retention evidence')
    if card in ('0202','compact-0202'):
        if not m.get('flight_verified') or m['level_asset_identity'] != ['behind_enemy_lines']:
            raise ValueError('Missing Forest flight or asset evidence')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if bool(re.search(r'Staging descent: frame=\d+ size32=1', log)) != candidate:
            raise ValueError('Unexpected Forest retention evidence')
        if card == 'compact-0202' and ('GOW3_RETAIN_DESCENT_LEVEL' in m['overrides'] or
                'size64=1' in log or 'Staging epilogue:' in log):
            raise ValueError('Unexpected full retention in compact control')
    if card in ('0402', 'timer-0402', 'copy-0402','combined-0402','stream-0402','final-0402'):
        if not m.get('flight_verified') or m['level_asset_identity'] != ['terrorist_attack']:
            raise ValueError('Missing Trains flight or asset evidence')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if card == 'timer-0402' and any(k in m['overrides'] for k in (
                'GOW3_PREPARE_PAIR_LEVEL', 'GOW3_RETAIN_PLATFORM_LEVEL',
                'GOW3_DISJOINT_TIMER_LABEL_WRITE', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL')):
            raise ValueError('Timer test includes unrelated overrides')
        if card == 'copy-0402' and any(k in m['overrides'] for k in (
                'GOW3_PREPARE_PAIR_LEVEL','GOW3_RETAIN_PLATFORM_LEVEL','GOW3_DISJOINT_TIMER_LABEL_WRITE')):
            raise ValueError('Copy test includes unrelated overrides')
        if card == 'combined-0402' and m['overrides'].get('GOW3_PREPARE_PAIR_LEVEL') != 'Trains':
            raise ValueError('Missing fixed Trains preparation')
        if card == 'stream-0402':
            check_embedded(m, (folder/'catalog-startup.log').read_text(),
                           'fb8bb9ceda8cf681c9423f5e904d74d8873a3a87e24b3a4cfba609e856760e48', 8674)
            check_train_stream(config[0], log, candidate)
        if card == 'final-0402':
            check_embedded(m, (folder/'catalog-startup.log').read_text(),
                           '315882ac8aa3a32d5318dac7871b3f79b047eb58d240ebe0a20eb54c472d55c8', 8683)
            digest = hashlib.sha256(json.dumps(m['route'],sort_keys=True).encode()).hexdigest()
            if (digest != '2cacaf5733a793344b72c3bf0219cb95bd4524198cf39356d9793814e78153af'
                    or m['duration_s'] != 100 or config[0].get('KZSF_COURTYARD_PROFILE') != 'auto'
                    or any(k.startswith('GOW3_RETAIN_') or k == 'GOW3_DISJOINT_TIMER_LABEL_WRITE'
                           for k in config[0])):
                raise ValueError('Unexpected Trains final controls')
        if (candidate and card in ('0402','final-0402')) or card in ('combined-0402','stream-0402'):
            claims = re.findall(r'Trains pair: claim type=([01]) frame=(\d+) size=67108864 remaining=0\b', log)
            if (len(claims) != 2 or {t for t, _ in claims} != {'0', '1'} or
                    claims[0][1] != claims[1][1] or log.count('Trains pair: claim') != 2):
                raise ValueError('Expected paired fully prepared 64 MiB claims in one frame')
        elif 'Trains pair:' in log:
            raise ValueError('Unexpected Trains preparation')
    if card in ('shaft-0703', 'upper-0703'):
        shaft = card == 'shaft-0703'
        if (not m.get('flight_verified') or m['level_asset_identity'] != ['the_spire']
                or m['duration_s'] != (85 if shaft else 51)
                or m['overrides'].get('GOW3_TRACE_STAGING_MISSES') != '1'):
            raise ValueError('Missing Industrial flight or staging evidence')
        poses = json.loads((folder/'flight-proof.json').read_bytes())['poses']
        z = [p['xyz'][2] for p in poses]
        if not z or not all(math.isfinite(h) for h in z) or not 161 <= z[0] <= 166:
            raise ValueError('Industrial start mismatch')
        if shaft:
            crossing = next((p['elapsed_since_hook_s'] for p in poses if p['xyz'][2] < 155), None)
            if crossing is None or not 43 <= crossing <= 50 or not 144 <= z[-1] <= 149:
                raise ValueError('Shaft descent did not match')
        elif min(z) < 160:
            raise ValueError('Unexpected upper floor descent')
        log = (folder/'capture-game.log').read_text(errors='replace')
        if candidate and 'Staging descent:' not in log:
            raise ValueError('Missing Industrial retention trace')
        if not candidate and 'Staging descent:' in log:
            raise ValueError('Unexpected retention in control')
    if card == '0502' and not (review_train_phase(folder) or {}).get('phase_matched'):
        raise ValueError('Carriage scene did not match reference')
    if card == '0203' and catalog:
        if (m['build_sha256'] != '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2'
                or m['duration_s'] != 100 or m['level_asset_identity'] != ['behind_enemy_lines']):
            raise ValueError('Wrong Forest build or scene')
    if card == '0704':
        if not m.get('flight_verified'):
            raise ValueError('Missing flight evidence')
        hits = (folder/'capture-game.log').read_text(errors='replace').count('Maintenance borrow:')
        if bool(hits) != (candidate and not catalog):
            raise ValueError(f'Borrow events {hits}, candidate={candidate}')
    return config


def compare(card, folders):
    if len(folders) != 4:
        raise ValueError('Expected four captures in ABBA order')
    if card in ('catalog-0603', 'catalog-0604'):
        if card == 'catalog-0604':
            build, duration, count = '8a3b3375dcebdb40312e0d032ce18bb28a3d1d1eaf6e6b8380eb9c307c05df04', 63, 8681
        else:
            build, duration, count = '3512add666d2f23a4a90a2879964eaad2b892541f50ca41ede65b7ad705974d2', 100, 8674
        configs = []
        for folder, arm in zip(folders, 'abba'):
            m = json.loads((folder/'manifest.json').read_bytes())
            if (m['build_sha256'] != build or m['duration_s'] != duration
                    or m['level_asset_identity'] != ['escape']
                    or 'GOW3_SHADER_CATALOG_DIR' in m['overrides']):
                raise ValueError('Unexpected Escape build or route')
            configs.append(validate(folder, card, arm == 'b',
                                    embedded=(build, count) if arm == 'a' else None))
    elif card in ('warm-0703', 'warm-0704', 'residual-0704'):
        configs = []
        for folder, arm in zip(folders, 'abba'):
            env, identity = validate(folder, 'shaft-0703', True) if card == 'warm-0703' else validate(folder, '0704', False)
            if card == 'residual-0704':
                m = json.loads((folder/'manifest.json').read_bytes())
                if (m['build_sha256'] != '7551f4c18fa371d28f5c2fb6dda4c1e697af5eca86ee354566e6539590186f62'
                        or m['duration_s'] != 58 or m['level_asset_identity'] != ['the_spire']
                        or any(k.startswith('GOW3_RETAIN_') for k in env)):
                    raise ValueError('Unexpected Maintenance residual controls')
            check_catalog(env, (folder/'catalog-startup.log').read_text(), arm == 'b', card)
            env.pop('KZSF_SHADER_CATALOG_DIR')
            configs.append((env, identity))
    else:
        configs = [validate(folder, card, arm == 'b') for folder, arm in zip(folders, 'abba')]
    if any(c != configs[0] for c in configs[1:]):
        raise ValueError('Mismatched controls')
    if len({json.loads((f/'manifest.json').read_bytes())['frames_sha256'] for f in folders}) != 4:
        raise ValueError('Repeated capture')


if __name__ == '__main__':
    compare(sys.argv[1], list(map(Path, sys.argv[2:])))
    print('Matched controls. Inspect route images and timing separately.')
