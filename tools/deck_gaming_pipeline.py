"""Run an autonomous deployed-build plan through Steam Gaming Mode and collect evidence.

Usage: python -B tools/deck_gaming_pipeline.py tools/deck-plan-fast-low-mip-ab.json
Password is prompted and kept only in memory. No player save is promoted.
"""
import getpass,json,re,shlex,sys,time,hashlib,subprocess,collections
from pathlib import Path
import paramiko
repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo/'tools'))
from deck_connection import deck_host
from deck_pipeline import collect
from deck_camera import validate_capture_flight
plan_path=Path(sys.argv[1]).resolve()
plan=json.loads(plan_path.read_text())
# Compare full run settings when the plan declares a single-variable A/B.
if 'compare_env_only' in plan:
    key = plan['compare_env_only']
    if not isinstance(key, str) or not key or len(plan['runs']) != 2:
        raise ValueError('compare_env_only requires one environment variable and exactly two runs')
    first, second = plan['runs']
    ignored = {'name', 'env'}
    if {k: v for k, v in first.items() if k not in ignored} != {
            k: v for k, v in second.items() if k not in ignored}:
        raise ValueError('Single-variable A/B runs must have identical non-environment settings')
    a, b = first.get('env', {}), second.get('env', {})
    changed = {k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k]}
    if changed != {key} or key not in a or key not in b:
        raise ValueError(f'Single-variable A/B expected {key} in both runs; got changes {sorted(changed)}')

# Validate the whole local package before launching any level on the Deck.
levels=set()
for spec in plan['runs']:
 scenario=json.loads((plan_path.parent/spec['scenario']).read_text())
 env=spec.get('env',{})
 if env.get('KZSF_TIMER_LABEL_LEVEL') and 'GOW3_DISJOINT_TIMER_LABEL_WRITE' in env:
  raise ValueError(f'{spec["name"]}: forced timer labels override the requested section list')
 layout=env.get('GOW3_STAGING_RESERVE_LAYOUT')
 if 'GOW3_STAGING_RESERVE_LAYOUT' in env:
  total_mib=0
  for entry in layout.split(',') if isinstance(layout,str) else ('',):
   match=re.fullmatch(r'[hd]:([0-9]{1,10}):([0-9]{1,10})',entry)
   if not match:
    raise ValueError(f'{spec["name"]}: invalid staging reserve entry {entry!r}')
   mib,count=map(int,match.groups())
   if not (16<=mib<=256 and mib%8==0 and 1<=count<=32):
    raise ValueError(f'{spec["name"]}: invalid staging reserve entry {entry!r}')
   total_mib+=mib*count
  if total_mib>512:
   raise ValueError(f'{spec["name"]}: staging reserve {total_mib} MiB exceeds 512 MiB')
 route=env.get('GOW3_BENCH_FLIGHT')
 stick_response = env.get('GOW3_INPUT_LATENCY_TRACE') == '1' and any(
  event.get('input') in ('rx=255', 'rx=0') for event in scenario.get('capture', []))
 if route and stick_response and not scenario.get('flight_capture_start'):
  raise ValueError(f'{spec["name"]}: stick response measurement conflicts with automatic camera flight during setup')
 if scenario.get('flight_capture_start') and not route:
  raise ValueError('Flight scenario missing camera route: '+spec['name'])
 seconds=spec.get('seconds',60)
 window=scenario.get('tracy_window')
 if window is not None:
  if spec.get('profile') != 'tracy' or scenario.get('renderdoc_full_route') is True or not isinstance(window,dict):
   raise ValueError(f'{spec["name"]}: tracy_window requires a standalone Tracy run')
  start=float(window['start_s'])
  duration=int(window['seconds'])
  if not (5 <= duration <= 10 and 0 <= start <= seconds-duration):
   raise ValueError(f'{spec["name"]}: Tracy window must be 5-10 seconds and fit within the route')
 if scenario.get('flight_capture_start'):
  try:
   validate_capture_flight(route,seconds)
  except ValueError as error:
   raise ValueError(f'{spec["name"]}: {error}') from error
 if any(not 0 <= t < seconds for t in scenario.get('screenshots_s',[])):
  raise ValueError('Screenshot outside capture interval: '+spec['name'])
 levels.add(spec.get('level',scenario.get('id')))
if plan.get('require_multiple_levels') and len(levels)<2:
 raise ValueError('This test package requires at least two different levels')

stamp=time.strftime('%Y%m%d-%H%M%S')
root='/home/deck/Games/Killzone'
out=repo.parent/'environment/logs/deck-bench'/(plan_path.stem+'-'+stamp)
out.mkdir(parents=True)
ssh=paramiko.SSHClient();ssh.load_host_keys(str(repo.parent/'environment/ssh/known_hosts'));ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
ssh.connect(deck_host(repo.parent),username='deck',password=getpass.getpass('Deck password: '),look_for_keys=False,allow_agent=False,timeout=10)
sftp=ssh.open_sftp()
def run(code):
 _,o,e=ssh.exec_command('python3 -B -c '+shlex.quote(code));result=o.read().decode();error=e.read().decode()
 if o.channel.recv_exit_status():raise RuntimeError(result+error)
 return result
print(run('''from pathlib import Path
import subprocess,shutil,json
root=Path('/home/deck/Games/Killzone').resolve()
assert subprocess.run(['pgrep','-x','gow3-probe'],stdout=subprocess.DEVNULL).returncode==1
assert not (root/'bench/steam-suite-active.json').exists()
# Linked native images in terminal runs are regenerable; preserve saves and
# all measurement evidence. Also handles interrupted/failed older suites.
for manifest in (root/'bench/runs').glob('*/manifest.json'):
 run=manifest.parent
 if json.loads(manifest.read_text()).get('status') not in ('captured','prepared','failed') or (run/'active.lock').exists():continue
 target=run/'user/out'
 assert target.resolve()==target and target.is_relative_to(root/'bench/runs')
 if target.exists():
  shutil.rmtree(target)
  print('Reclaimed generated native image:',run.name)
print('Free GiB',shutil.disk_usage(root).free/2**30)
'''),flush=True)
def release_archived_trace(path):
 if not path.is_file():
  return
 remote_run=root+'/bench/runs/'+path.parent.name
 source=remote_run+'/'+path.name
 try:
  stat_result=sftp.stat(source)
  if stat_result.st_size!=path.stat().st_size:return
  with sftp.open(remote_run+'/manifest.json') as stream:
   manifest=json.load(stream)
  if manifest.get('status')!='captured':return
 except FileNotFoundError:return
 with path.open('rb') as stream:
  digest=hashlib.file_digest(stream,'sha256').hexdigest()
 guard='test ! -e '+shlex.quote(remote_run+'/active.lock')+' && test -f '+shlex.quote(source)+' && test ! -L '+shlex.quote(source)
 _,stdout,_=ssh.exec_command(guard+' && sha256sum '+shlex.quote(source))
 result=stdout.read().decode().split()
 if stdout.channel.recv_exit_status()==0 and result and result[0]==digest:
  sftp.remove(source)
  print(f'{path.name} verified on D:',path.parent.name,flush=True)

if any(spec.get('profile')=='cpu' for spec in plan['runs']):
 for old_trace in out.parent.glob('*/*/perf.data'):
  release_archived_trace(old_trace)
if plan.get('release_archived_tracy'):
 for old_trace in out.parent.glob('*/*/trace.tracy'):
  release_archived_trace(old_trace)
for name in ('deck_bench.py','deck_bench_suite.py','deck_steam_suite.py','deck_profilers.py','deck_slow_window.py','deck_loop_counts.py','deck_camera.py','deck_retention.py','deck_snapshot.py','deck_shader_prepare.py','deck_bench_report.py','deck_hitches.py','deck_gamescope.py','benchmark.py','deck_play.py','deck-steam-record.sh'):
 data=(repo/'tools'/name).read_bytes().replace(b'\r\n',b'\n')
 with sftp.open(root+'/'+name,'wb') as f:f.write(data)
sftp.chmod(root+'/deck-steam-record.sh',0o755)
for spec in plan['runs']:
 spec['name']=stamp+'-'+spec['name']
 scenario=(plan_path.parent/spec['scenario']).resolve()
 remote=root+'/bench/scenarios/'+hashlib.sha256(scenario.read_bytes()).hexdigest()+'.json'
 sftp.put(str(scenario),remote);spec['scenario']=remote
plan['remove_generated_out']=True
remote_plan=root+'/bench/'+out.name+'.json'
with sftp.open(remote_plan,'w') as f:f.write(json.dumps(plan))
(out/'plan.json').write_text(json.dumps(plan,indent=2))
request=dict(plan=remote_plan,log=remote_plan+'.log',status=remote_plan+'.status')
with sftp.open(root+'/bench/steam-suite-request.json','w') as f:f.write(json.dumps(request))
run('''import os,subprocess
from pathlib import Path
pid=subprocess.check_output(['pgrep','-x','steam'],text=True).split()[0]
env=dict(os.environ)
for entry in (Path('/proc')/pid/'environ').read_bytes().split(b'\\0'):
 if b'=' in entry:
  k,v=entry.split(b'=',1)
  if k.decode() in ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS'):env[k.decode()]=v.decode()
subprocess.run(['/usr/bin/steam','steam://rungameid/11644819240539652096'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
''')
print('Evidence:',out,flush=True)
offset=0
collected=set()
try:
 deadline=time.monotonic()+max(3600, sum(r.get('seconds',60)+600 for r in plan['runs']))
 from deck_sync_dialog import confirm_sync
 next_dialog_check=time.monotonic()+4
 dialog_confirmed=False
 wake_attempted=set()
 while time.monotonic()<deadline:
  if not dialog_confirmed and time.monotonic()>=next_dialog_check:
   next_dialog_check=time.monotonic()+10
   try:
    dialog_confirmed=confirm_sync(ssh,sftp,remote_plan,wake_attempted)
    if dialog_confirmed: print('Confirmed recognised Steam sync dialog',flush=True)
   except (OSError,RuntimeError) as exc:
    print('Steam dialog check:',exc,flush=True)
  try:
   with sftp.open(request['log']) as f:f.seek(offset);chunk=f.read();offset+=len(chunk)
   if chunk:print(chunk.decode(errors='replace'),end='',flush=True)
  except FileNotFoundError:pass
  # Collect each finished level while later levels run. Never inspect a live
  # run as a completed performance result or make the Deck hold a scene idle.
  for spec in plan['runs']:
   if spec['name'] in collected:continue
   remote_run=root+'/bench/runs/'+spec['name']
   try:
    with sftp.open(remote_run+'/manifest.json') as f:finished=json.load(f)
    if finished.get('status') in ('captured','prepared','failed'):
     collect(sftp,remote_run,out/spec['name']);collected.add(spec['name'])
     if spec.get('profile')=='cpu':release_archived_trace(out/spec['name']/'perf.data')
     if spec.get('profile')=='tracy' and plan.get('release_archived_tracy'):
      release_archived_trace(out/spec['name']/'trace.tracy')
     if plan.get('review_checkpoint_starts'):
      from deck_campaign_priorities import report
      report(out)
     print('Collected completed level:',spec['name'],flush=True)
   except (FileNotFoundError,json.JSONDecodeError):pass
  try:
   with sftp.open(request['status']) as f:status=json.load(f)
   break
  except FileNotFoundError:time.sleep(3)
 else:raise TimeoutError('Suite monitoring deadline exceeded')
finally:
 for spec in plan['runs']:
  if spec['name'] in collected:continue
  try:collect(sftp,root+'/bench/runs/'+spec['name'],out/spec['name'])
  except FileNotFoundError:pass
 if plan.get('archive_extra_recipes'):
  for spec in plan['runs']:
   name=spec['name']
   target=out/name/'extra-shader-recipes.zip'
   try:
    target.parent.mkdir(exist_ok=True)
    source=root+'/bench/runs/'+name+'/'+target.name
    sftp.stat(source)
    sftp.get(source,str(target.with_suffix('.part')))
    target.with_suffix('.part').replace(target)
   except FileNotFoundError:pass
 try:sftp.get(request['log'],str(out/'suite.log'))
 except FileNotFoundError:pass
 ssh.close()
print('Status',status,flush=True)
for spec in plan['runs']:
 folder = out / spec['name']
 if (spec.get('profile') == 'renderdoc' and
         (folder / 'renderdoc-captures.json').is_file() and
         (folder / 'renderdoc-replay.log').is_file() and
         not (folder / 'renderdoc-replay.json').is_file()):
  converter = (repo.parent / 'environment/profilers/windows-renderdoc'
               / 'RenderDoc_1.47_64/renderdoccmd.exe')
  if converter.is_file() and sys.platform == 'win32':
   from deck_renderdoc_offline import offline_review
   try:
    commands = offline_review(folder, converter)
    print(spec['name'], 'offline RenderDoc draw count:', commands['draw_commands'], flush=True)
   except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
    print(spec['name'], 'offline RenderDoc export failed:', error, flush=True)
if plan.get('review_checkpoint_starts'):
 from deck_checkpoint_flights import review_starts
 review_starts(out,plan['runs'])
# Analyze collected images on the host after the last capture to avoid changing timing.
for manifest in sorted(out.glob('*/manifest.json')):
 from deck_train_phase import review_train_phase
 train_phase = review_train_phase(manifest.parent)
 if train_phase and not train_phase['phase_matched']:
  print('Train phase mismatch; exclude from route A/B:', manifest.parent.name, flush=True)
 if 'the_spire' in (json.loads(manifest.read_text()).get('level_asset_identity') or []):
  from deck_visual_noise import scan_run
  suspects = scan_run(manifest.parent)
  if suspects:print('Review noisy frames:', manifest.parent.name, suspects, flush=True)

if status['exit_code'] == 0 and plan.get('compare_env_only') == 'KZSF_TIMER_LABEL_LEVEL':
 from deck_section_transition import review_label_pair
 label_report = review_label_pair(out, plan['runs'])
 (out/'timer-label-pair.json').write_text(json.dumps(label_report, indent=2))
 if not label_report['passed']:
  raise RuntimeError('Timer label A/B unverified: ' + str(label_report))

if status['exit_code']==0 and any(r.get('env',{}).get('GOW3_TEXTURE_MIP_PREALLOC') in ('trace','1') for r in plan['runs']):
 counts=collections.Counter()
 for f in out.glob('*/manifest.json'):
  m=json.loads(f.read_text());counts[(m['route']['id'],m['overrides'].get('GOW3_TEXTURE_MIP_PREALLOC'))]+=1
 routes={route for route,mode in counts}
 single_ab=bool(routes) and all(counts[(route,'trace')]==counts[(route,'1')]==1 for route in routes)
 if plan.get('baseline_suite') or single_ab:
  baseline=(out.parent/plan['baseline_suite']).resolve() if plan.get('baseline_suite') else out
  assert baseline.parent==out.parent.resolve()
  subprocess.run([sys.executable,'-B',str(repo/'tools/deck_mip_compare.py'),str(baseline),str(out)],check=True)
 else:
  for script in ('deck_mip_report.py','deck_streaming_report.py'):
   subprocess.run([sys.executable,'-B',str(repo/'tools'/script),str(out)],check=True)
if status['exit_code']==0 and not plan.get('preparation_only') and not any(r.get('env',{}).get('GOW3_TEXTURE_MIP_PREALLOC') in ('trace','1') for r in plan['runs']):
 subprocess.run([sys.executable,'-B',str(repo/'tools/deck_streaming_report.py'),str(out)],check=True)
 if plan.get('comparison_env'):
  baseline=(out.parent/plan['baseline_suite']).resolve() if plan.get('baseline_suite') else out
  assert baseline.parent==out.parent.resolve()
  if any(not json.loads(f.read_bytes())['phase_matched'] for suite in {baseline,out} for f in suite.glob('*/train-phase.json')):
   print('Skipped suite comparison: train phase differs or its screenshot is missing.', flush=True)
   sys.exit(status['exit_code'])
  command=[sys.executable,'-B',str(repo/'tools/deck_mip_compare.py'),str(baseline),str(out)]
  for key in plan['comparison_env']:command+=['--allow-env',key]
  subprocess.run(command,check=True)
sys.exit(status['exit_code'])
