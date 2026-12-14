#!/usr/bin/env python3
"""Windows -> Deck suite -> local evidence. Password stays in memory; pinned SSH host key."""
import argparse
import getpass
import hashlib
import json
from pathlib import Path
import posixpath
import re
import shlex
import stat
import subprocess
import shutil
import time
import paramiko
from deck_connection import deck_host
import deck_retention


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def execute(ssh, command):
    _, stdout, stderr = ssh.exec_command(command)
    output = stdout.read().decode(errors='replace')
    error = stderr.read().decode(errors='replace')
    if stdout.channel.recv_exit_status():
        raise RuntimeError(error or output or command)
    return output


def release_renderdoc_scratch(sftp, remote, local, entries):
    scratch = [entry for entry in entries
               if stat.S_ISREG(entry.st_mode)
               and re.fullmatch(r'rdoc_[0-9]+_[0-9]+[.]bin', entry.filename)]
    if not scratch or any(entry.filename == 'active.lock' for entry in entries):
        return
    metadata = local / 'renderdoc-captures.json'
    manifest = local / 'manifest.json'
    if not metadata.is_file() or not manifest.is_file():
        return
    run = json.loads(manifest.read_text(encoding='utf-8'))
    if run.get('status') != 'captured' or run.get('renderdoc_scope') not in ('single_frame', 'full_route'):
        return

    captures = json.loads(metadata.read_text(encoding='utf-8'))
    if len(captures) != 1:
        return
    capture, = captures
    name = capture['file']
    if Path(name).name != name or not name.endswith('.rdc'):
        return
    archive = local / name
    if not archive.is_file() or archive.stat().st_size != capture['bytes'] or sha(archive) != capture['sha256']:
        return

    removed = []
    for entry in scratch:
        path = posixpath.join(remote, entry.filename)
        try:
            current = sftp.lstat(path)
            if not stat.S_ISREG(current.st_mode) or current.st_size != entry.st_size:
                continue
            sftp.remove(path)
        except FileNotFoundError:
            continue
        removed.append(dict(file=entry.filename, bytes=entry.st_size))
    if removed:
        receipt = dict(capture=name, sha256=capture['sha256'], removed=removed)
        (local / 'renderdoc-scratch-removed.json').write_text(json.dumps(receipt, indent=2) + '\n',
                                                             encoding='utf-8')

def collect(sftp, remote, local):
    local.mkdir(parents=True, exist_ok=True)
    entries = sorted(sftp.listdir_attr(remote), key=lambda e: e.filename)
    captures = [e.filename for e in entries if e.filename.endswith('.rdc')]
    skipped = []
    for entry in entries:
        if entry.filename == 'user':
            # Preserve actual applied settings and hook startup messages without
            # transferring generated native images, saves or shader caches.
            try:
                sftp.get(posixpath.join(remote,'user/settings.ini'), str(local/'runtime-settings.ini'))
                log_root = posixpath.join(remote,'user/logs')
                for folder in sorted(sftp.listdir(log_root), reverse=True):
                    try:
                        with sftp.open(posixpath.join(log_root,folder,'game.log'),'rb') as log:
                            (local/'runtime-game-head.log').write_bytes(log.read(256*1024))
                        try:
                            with sftp.open(posixpath.join(log_root,folder,'errors.log'),'rb') as log:
                                (local/'runtime-errors-head.log').write_bytes(log.read(256*1024))
                            manifest_path=local/'manifest.json'
                            metadata=json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
                            if metadata.get('overrides',{}).get('GOW3_TEXTURE_MIP_PREALLOC') in ('trace','1'):
                                error_path=posixpath.join(log_root,folder,'errors.log')
                                limit_mib = 64 if metadata.get('overrides',{}).get('GOW3_TEXTURE_FINGERPRINT') == '1' else 16
                                if sftp.stat(error_path).st_size<=limit_mib*1024*1024:
                                    sftp.get(error_path,str(local/'runtime-errors-full.log'))
                        except FileNotFoundError:
                            pass
                        break
                    except FileNotFoundError:
                        continue
            except FileNotFoundError:
                pass
            continue
        if entry.filename in ('cold-cache', 'cold-gpu-cache'):
            continue
        if entry.filename.endswith('.rdc') and (entry.filename != captures[0] or entry.st_size > 2*1024**3):
            skipped.append({'file': entry.filename, 'bytes': entry.st_size,
                            'reason': 'Unexpected extra capture or exceeded capture budget'})
            continue
        source = posixpath.join(remote, entry.filename)
        target = local / entry.filename
        if stat.S_ISDIR(entry.st_mode):
            collect(sftp, source, target)
        elif stat.S_ISREG(entry.st_mode):
            if entry.filename == 'trace.tracy':
                partial = target.with_suffix('.tracy.part')
                sftp.get(source, str(partial))
                if partial.stat().st_size != entry.st_size:
                    raise IOError('Incomplete Tracy transfer: ' + source)
                partial.replace(target)
            else:
                sftp.get(source, str(target))
    if skipped:
        (local / 'transfer-omissions.json').write_text(json.dumps(skipped, indent=2))
    release_renderdoc_scratch(sftp, remote, local, entries)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan', type=Path)
    p.add_argument('--host')
    p.add_argument('--user', default='deck')
    p.add_argument('--root', default='/home/deck/Games/Killzone')
    p.add_argument('--build-first', action='store_true')
    p.add_argument('--artifact', action='append', default=[], help='Alias=local AppImage path; plan build refers to alias')
    a = p.parse_args()
    workspace = Path(__file__).resolve().parents[2]
    evidence_root = workspace / 'environment/logs/deck-bench'
    deck_retention.sweep(evidence_root, apply=True)
    plan = json.loads(a.plan.read_text(encoding='utf-8-sig'))
    if a.build_first:
        builder = 'Build-Profile.ps1' if any(r.get('profile') == 'tracy' for r in plan['runs']) else 'Build-AppImage.ps1'
        try:
            subprocess.run(['powershell', '-NoProfile', '-File', str(workspace / 'environment' / builder)], check=True)
        finally:
            subprocess.run(['wsl', '--terminate', 'KZSF-Build'], check=False)
    from deck_bench_suite import commands
    commands(plan, Path('nonexistent-validation-root'))  # validate names/options before connecting
    output = workspace / 'environment/logs/deck-bench' / (a.plan.stem + '-' + time.strftime('%Y%m%d-%H%M%S'))
    output.mkdir(parents=True, exist_ok=False)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for run in plan['runs']:
        run['case_name'] = run['name']
        run['name'] = stamp + '-' + run['name']
    code = None
    ssh = paramiko.SSHClient()
    ssh.load_host_keys(str(workspace / 'environment/ssh/known_hosts'))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    password = getpass.getpass('Deck password: ')
    ssh.connect(deck_host(workspace, a.host), username=a.user, password=password, look_for_keys=False, allow_agent=False, timeout=10)
    password = None
    remote_plan = a.root + '/bench/' + output.name + '.json'
    sftp = ssh.open_sftp()
    try:
        execute(ssh, 'mkdir -p ' + shlex.quote(a.root + '/bench/scenarios'))
        for name in ('deck_bench.py', 'deck_bench_suite.py', 'deck_bench_report.py', 'deck_snapshot.py', 'deck_profilers.py', 'deck_retention.py', 'deck_camera.py', 'deck_hitches.py', 'benchmark.py'):
            sftp.put(str(Path(__file__).with_name(name)), a.root + '/' + name)
            (output / 'scripts').mkdir(exist_ok=True)
            shutil.copyfile(Path(__file__).with_name(name), output / 'scripts' / name)
        # Retirement is explicit; unreviewed runs and referenced A/B evidence stay protected.
        for folder in deck_retention.runs(evidence_root):
            marker = folder / 'retention.json'
            if marker.is_file():
                remote_folder = a.root + '/bench/runs/' + folder.name
                try:
                    sftp.stat(remote_folder + '/manifest.json')
                    sftp.put(str(marker), remote_folder + '/retention.json')
                except FileNotFoundError:
                    pass
        cleanup = execute(ssh, 'python3 -B ' + shlex.quote(a.root + '/deck_retention.py') + ' ' +
                          shlex.quote(a.root + '/bench/runs') + ' --apply')
        (output / 'remote-cleanup.json').write_text(cleanup)
        modes = {run.get('profile') for run in plan['runs']}
        if 'tracy' in modes:
            execute(ssh, 'mkdir -p ' + shlex.quote(a.root + '/profilers/tracy'))
            for name in ('tracy-capture', 'tracy-csvexport'):
                source = workspace / 'environment/profilers/tracy' / name
                remote = a.root + '/profilers/tracy/' + name
                sftp.put(str(source), remote)
                sftp.chmod(remote, 0o755)
                if execute(ssh, 'sha256sum ' + shlex.quote(remote)).split()[0] != sha(source):
                    raise RuntimeError('Tracy tool checksum mismatch')
        if 'renderdoc' in modes:
            source = workspace / 'environment/downloads/renderdoc_1.47.tar.gz'
            execute(ssh, 'mkdir -p ' + shlex.quote(a.root + '/profilers'))
            remote = a.root + '/profilers/renderdoc_1.47.tar.gz'
            sftp.put(str(source), remote)
            if execute(ssh, 'sha256sum ' + shlex.quote(remote)).split()[0] != sha(source):
                raise RuntimeError('RenderDoc package checksum mismatch')
            execute(ssh, 'tar -xf ' + shlex.quote(remote) + ' -C ' + shlex.quote(a.root + '/profilers'))
        builds = {}
        artifact_options = [alias + '=' + str((a.plan.resolve().parent / path).resolve())
                            for alias, path in plan.get('artifacts', {}).items()] + a.artifact
        for item in artifact_options:
            alias, sep, file = item.partition('=')
            if not sep:
                raise ValueError('--artifact requires Alias=path')
            artifact = Path(file).resolve()
            digest = sha(artifact)
            folder = a.root + '/bench/builds/' + digest
            execute(ssh, 'mkdir -p ' + shlex.quote(folder))
            try:
                existing = execute(ssh, 'sha256sum ' + shlex.quote(folder + '/game.AppImage')).split()[0]
            except RuntimeError:
                existing = None
            if existing != digest:
                sftp.put(str(artifact), folder + '/game.AppImage')
                if execute(ssh, 'sha256sum ' + shlex.quote(folder + '/game.AppImage')).split()[0] != digest:
                    raise RuntimeError('Artifact checksum mismatch')
            try:
                with sftp.open(folder + '/source.sha256') as f:
                    extracted = f.read().decode().strip()
                sftp.stat(folder + '/squashfs-root/AppRun')
            except FileNotFoundError:
                extracted = None
            if extracted != digest:
                execute(ssh, 'cd ' + shlex.quote(folder) + ' && chmod +x game.AppImage && ./game.AppImage --appimage-extract >/dev/null')
                with sftp.open(folder + '/source.sha256', 'w') as f:
                    f.write(digest + '\n')
            builds[alias] = digest
        for run in plan['runs']:
            if run.get('build') in builds:
                run['build'] = builds[run['build']]
            if 'scenario' in run:
                path = (a.plan.resolve().parent / run['scenario']).resolve()
                scenario = json.loads(path.read_text())
                if not scenario['snapshot'].startswith('/'):
                    raise ValueError('Uploaded scenario must name an absolute Deck snapshot path')
                remote = a.root + '/bench/scenarios/' + sha(path) + '.json'
                sftp.put(str(path), remote)
                run['scenario'] = remote
        with sftp.open(remote_plan, 'w') as f:
            f.write(json.dumps(plan))
        (output / 'plan.json').write_text(json.dumps(plan, indent=2))
        # One remote command owns the entire sequential run; no manual scene interaction.
        channel = ssh.get_transport().open_session()
        channel.exec_command('cd ' + shlex.quote(a.root) + ' && python3 -B -u deck_bench_suite.py ' + shlex.quote(remote_plan) + ' 2>&1')
        with (output / 'suite.log').open('w') as log:
            while not channel.exit_status_ready() or channel.recv_ready():
                if channel.recv_ready():
                    chunk = channel.recv(65536).decode(errors='replace')
                    print(chunk, end='', flush=True)
                    log.write(chunk)
                    log.flush()
                else:
                    time.sleep(.2)
        code = channel.recv_exit_status()
        (output / 'exit-code.txt').write_text(str(code))
    finally:
        # Preserve diagnostics on failures too. Do not copy generated game binaries/saves.
        for run in plan['runs']:
            try:
                collect(sftp, a.root + '/bench/runs/' + run['name'], output / run['name'])
            except FileNotFoundError:
                pass
        sftp.close()
        ssh.close()
        print('Evidence:', output, flush=True)
    if code:
        raise SystemExit(code)


if __name__ == '__main__':
    main()
