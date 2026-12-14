"""Project-local profiler lifecycle. Used by the scenario runner, never interactive UI."""
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import time
from benchmark import digest, write


_STACK_SYSCALLS = frozenset({
    'futex', 'ioctl', 'sched_yield', 'getrusage', 'mprotect', 'clock_nanosleep', 'nanosleep',
})
_SYSCALL_THREADS = {'gpu': 'shadPS4:GpuCom', 'present': 'shadPS4:Present'}


class Profilers:
    def __init__(self, root, dest, mode, seconds, debug_collector=False, stack_filter=None, syscall_target="gpu"):
        self.root, self.dest, self.mode, self.seconds = root, dest, mode, seconds
        self.capture = None
        self.log = None
        self.tracy = root / 'profilers/tracy'
        self.renderdoc = root / 'profilers/renderdoc_1.47'
        self.debug_collector = debug_collector
        self.frame_deadline = None
        self.stack_deadline = None
        self.syscall_target = syscall_target
        if syscall_target != "main" and syscall_target not in _SYSCALL_THREADS:
            raise ValueError("Unsupported syscall target")
        self.stack_stop_requested = False
        self.stack_filter = stack_filter or os.environ.get('KZSF_SYSCALL_STACK_FILTER', 'futex,ioctl,sched_yield')
        if mode == 'syscall-stacks' and any(x not in _STACK_SYSCALLS for x in self.stack_filter.split(',')):
            raise ValueError('Unsupported syscall stack filter')

    def environment(self):
        env = {}
        versions = {}
        if self.mode in ('syscalls', 'syscall-stacks'):
            tool = shutil.which('strace')
            if not tool:
                raise ValueError('strace unavailable; no system installation attempted')
            versions['strace'] = digest(Path(tool))
            env['GOW3_DEBUG_PTRACER'] = str(os.getpid())
        if self.mode == 'gpu':
            env.update(GOW3_CAPTURE_TRIGGER=str(self.dest / 'native-frame.trigger'),
                       GOW3_CAPTURE_DIR=str(self.dest / 'native-frame'))
        if self.mode == 'tracy':
            for name in ('tracy-capture', 'tracy-csvexport'):
                path = self.tracy / name
                if not path.is_file():
                    raise ValueError('Missing profiler tool: ' + str(path))
                versions[name] = digest(path)
        if self.mode == 'renderdoc':
            library = next(iter(self.renderdoc.rglob('librenderdoc.so')), None)
            layer = next(iter(self.renderdoc.rglob('*capture*.json')), None)
            if library is None or layer is None:
                raise ValueError('Portable RenderDoc library/layer missing')
            versions['renderdoc'] = digest(library)
            config = json.loads(layer.read_text())
            config['layer']['library_path'] = str(library.resolve())
            layers = self.dest / 'vulkan-layers'
            layers.mkdir()
            write(layers / 'renderdoc.json', config)
            env.update(KZSF_RENDERDOC_LIBRARY=str(library.resolve()),
                       KZSF_RENDERDOC_OUTPUT=str(self.dest / 'frame'),
                       KZSF_RENDERDOC_TRIGGER=str(self.dest / 'renderdoc.trigger'),
                       VK_LAYER_PATH=str(layers), VK_INSTANCE_LAYERS='VK_LAYER_RENDERDOC_Capture',
                       ENABLE_VULKAN_RENDERDOC_CAPTURE='1',
                       GOW3_CAPTURE_TRIGGER=str(self.dest / 'native-frame.trigger'),
                       GOW3_CAPTURE_DIR=str(self.dest / 'native-frame'))
        write(self.dest / 'profiler-tools.json', versions)
        return env

    def start(self, pid=None):
        if self.mode in ('syscalls', 'syscall-stacks'):
            if pid is None:
                raise ValueError('Native PID required for syscall capture')
            tid = pid
            if self.syscall_target != 'main':
                prefix = _SYSCALL_THREADS[self.syscall_target]
                threads = [p for p in Path(f'/proc/{pid}/task').iterdir()
                           if (p/'comm').read_text().strip().startswith(prefix)]
                if len(threads) != 1:
                    raise RuntimeError(f'{self.syscall_target} thread is missing or ambiguous')
                tid = int(threads[0].name)
            write(self.dest/'syscalls-target.json', dict(pid=pid, tid=tid, target=self.syscall_target,
                wall_s=time.time(), monotonic_s=time.monotonic(), scope='Single thread with ptrace overhead'))
            self.log = (self.dest/'syscalls-collector.log').open('w')
            command = ['strace', '-c', '-S', 'time', '-p', str(tid),
                       '-o', str(self.dest/'syscalls-summary.txt')]
            if self.mode == 'syscall-stacks':
                trace_filter = self.stack_filter
                if any(x not in _STACK_SYSCALLS for x in trace_filter.split(',')):
                    raise ValueError('Unsupported syscall stack filter')
                command = ['strace', '-k', '-tt', '-T', '-e', 'trace='+trace_filter, '-p', str(tid),
                           '-o', str(self.dest/'syscalls-stacks.txt')]
                self.stack_deadline = time.monotonic() + 3
                (self.dest/'process-maps.txt').write_text(Path(f'/proc/{pid}/maps').read_text())
            self.capture = subprocess.Popen(command, stdout=self.log,
                stderr=subprocess.STDOUT, start_new_session=True, preexec_fn=self.disable_core_dump)
        if self.mode == 'tracy':
            self.log = (self.dest / 'tracy-capture.log').open('w')
            command = [str(self.tracy / 'tracy-capture'), '-a', '127.0.0.1',
                '-o', str(self.dest / 'trace.tracy'), '-s', str(self.seconds), '-m', '10']
            if self.debug_collector:
                command = ['gdb', '--batch', '--return-child-result', '-ex', 'run', '-ex', 'thread apply all bt', '--args'] + command
            self.capture = subprocess.Popen(command,
                stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True,
                preexec_fn=self.disable_core_dump)

    @staticmethod
    def disable_core_dump():
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    def check(self):
        if self.mode == 'syscall-stacks' and self.capture and self.capture.poll() is None:
            path = self.dest/'syscalls-stacks.txt'
            if (self.stack_deadline is not None and time.monotonic() >= self.stack_deadline) or (path.exists() and path.stat().st_size > 8*1024**2):
                self.stack_stop_requested = True
                self.capture.send_signal(signal.SIGINT)
                self.stack_deadline = None
        expected = (None, 0, -signal.SIGINT) if self.mode == 'syscall-stacks' and self.stack_stop_requested else (None, 0)
        if self.capture and self.capture.poll() not in expected:
            raise RuntimeError(f'{self.mode} collector exited with {self.capture.returncode}; inspect collector log')
    def trigger_frame(self):
        (self.dest / 'native-frame.trigger').touch()
        if self.mode == 'renderdoc':
            (self.dest / 'renderdoc.trigger').touch()
            self.frame_deadline = time.monotonic() + 90

    def frame_pending(self):
        if self.frame_deadline is None or (self.dest / 'renderdoc.trigger.done').is_file():
            return False
        if time.monotonic() > self.frame_deadline:
            raise RuntimeError('RenderDoc did not complete its frame within 90 seconds')
        return True

    def finish(self):
        if self.mode in ('syscalls', 'syscall-stacks'):
            if self.capture.poll() is None:
                self.capture.send_signal(signal.SIGINT)
            self.capture.wait(timeout=5)
            self.log.flush()
            report = self.dest/('syscalls-stacks.txt' if self.mode == 'syscall-stacks' else 'syscalls-summary.txt')
            markers = [x+'(' for x in self.stack_filter.split(',')] if self.mode == 'syscall-stacks' else ['total']
            if not report.is_file() or not any(x in report.read_text() for x in markers):
                raise RuntimeError('No syscall evidence produced; inspect syscalls-collector.log')
        if self.mode == 'tracy':
            if self.capture.wait(timeout=60) != 0:
                raise RuntimeError('Tracy capture failed; inspect tracy-capture.log')
            self.log.flush()
            trace = self.dest / 'trace.tracy'
            if not trace.is_file() or trace.stat().st_size < 1024:
                raise RuntimeError('Tracy produced no valid trace')
            capture_log = (self.dest / 'tracy-capture.log').read_text()
            span = next((line.removeprefix('Time span: ').strip()
                         for line in capture_log.splitlines() if line.startswith('Time span: ')), '')
            if not span:
                raise RuntimeError('Tracy capture duration missing')
            duration = 0.0
            if span.endswith(' ms'):
                duration = float(span[:-3]) / 1000
            else:
                for part in span.removesuffix(' s').split(':'):
                    duration = duration * 60 + float(part)
            if duration + 0.5 < self.seconds:
                raise RuntimeError(f'Tracy recorded {span} of {self.seconds}s; partial trace retained')
            if 'Instrumentation failure' in capture_log:
                raise RuntimeError('Tracy reports invalid instrumentation')
            for name, flags in [('tracy-cpu.csv', []), ('tracy-gpu.csv', ['-g'])]:
                with (self.dest / name).open('w') as output:
                    subprocess.run([str(self.tracy / 'tracy-csvexport'), *flags, str(trace)],
                                   stdout=output, stderr=subprocess.PIPE, timeout=60, check=True)
            if len((self.dest / 'tracy-cpu.csv').read_text().splitlines()) < 2:
                raise RuntimeError('Trace has no CPU zones; check instrumented build')
            if len((self.dest / 'tracy-gpu.csv').read_text().splitlines()) < 2:
                raise RuntimeError('Trace has no GPU zones; check Vulkan Tracy context')
        if self.mode == 'renderdoc':
            captures = list(self.dest.glob('*.rdc'))
            if not (self.dest / 'renderdoc.trigger.done').is_file():
                raise RuntimeError('RenderDoc API did not confirm a completed capture')
            if not captures or any(p.stat().st_size < 1024 for p in captures):
                raise RuntimeError('RenderDoc did not produce a capture')
            tool = next(iter(self.renderdoc.rglob('renderdoccmd')), None)
            with (self.dest / 'renderdoc-validation.log').open('w') as output:
                subprocess.run([str(tool), 'thumb', '-o', str(self.dest / 'renderdoc-thumbnail.jpg'), str(captures[0])],
                               stdout=output, stderr=subprocess.STDOUT, timeout=30, check=True)
            write(self.dest / 'renderdoc-captures.json', [{'file': p.name, 'bytes': p.stat().st_size,
                                                        'sha256': digest(p)} for p in captures])

    def verify_replay(self, check_temperature, display_env):
        capture, = self.dest.glob('*.rdc')
        helper = self.root / 'profilers/deck-renderdoc-replay'
        library = self.root / 'profilers/librenderdoc-stream.so'
        if not helper.is_file() or not library.is_file():
            raise RuntimeError('Missing Deck RenderDoc replay tools')
        env = dict(os.environ, LD_PRELOAD=str(library), KZSF_RDOC_STREAM_MEMORY='1')
        for key in ('DISPLAY', 'XDG_RUNTIME_DIR', 'XAUTHORITY', 'WAYLAND_DISPLAY'):
            if key in display_env:
                env[key] = display_env[key]
        image = self.dest / 'renderdoc-present.png'
        deadline = time.monotonic() + 120
        with (self.dest / 'renderdoc-replay.log').open('w') as log:
            reason = check_temperature()
            if reason:
                raise RuntimeError(reason)
            process = subprocess.Popen([str(helper), str(capture), str(image)], env=env,
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                while process.poll() is None:
                    reason = check_temperature()
                    if reason or time.monotonic() >= deadline:
                        raise RuntimeError(reason or 'RenderDoc replay timed out')
                    time.sleep(.25)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
        if process.returncode or not image.is_file():
            raise RuntimeError(f'RenderDoc Present readback failed ({process.returncode})')
        write(self.dest / 'renderdoc-replay.json', dict(present_sha256=digest(image),
                                                       library_sha256=digest(library)))

    def close(self):
        if self.capture and self.capture.poll() is None:
            # Ask Tracy to flush before forced termination on failures.
            self.capture.send_signal(signal.SIGINT)
            try:
                self.capture.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.capture.pid, signal.SIGKILL)
                self.capture.wait()
        if self.log:
            self.log.close()
