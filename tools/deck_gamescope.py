"""Capture the existing Steam overlay logger; restore session settings on exit."""
import json
import os
from pathlib import Path
import subprocess
import time

class GamescopeCapture:
    def __init__(self, dest, env, limit=None, duration=30):
        self.dest, self.env, self.limit = Path(dest), env, limit
        self.config = self.original = self.old_limit = None
        self.duration, self.restarted = duration, False
        self.raw = self.dest / 'gamescope-raw'

    def prop(self):
        out = subprocess.check_output(['xprop','-root','GAMESCOPE_FPS_LIMIT'],env=self.env,text=True,timeout=5)
        return int(out.rsplit('=',1)[1].strip())

    def set_limit(self, value):
        subprocess.run(['gamescopectl','debug_set_fps_limit',str(30 if value == 30 else 0)],env=self.env,check=True,timeout=15)
        subprocess.run(['xprop','-root','-f','GAMESCOPE_FPS_LIMIT','32c','-set','GAMESCOPE_FPS_LIMIT',str(value)],env=self.env,check=True,timeout=15)

    def prepare(self):
        if self.limit not in (None,0,30):raise ValueError('Supported Gamescope limits: unchanged, disabled, or 30')
        if not 1 <= self.duration <= 600:raise ValueError('Invalid overlay capture duration')
        pids=subprocess.check_output(['pgrep','-x','mangoapp'],text=True,timeout=5).split()
        if len(pids)!=1: raise RuntimeError('Expected one Steam mangoapp')
        settings=dict(x.split(b'=',1) for x in (Path('/proc')/pids[0]/'environ').read_bytes().split(bytes([0])) if b'=' in x)
        self.env = dict(self.env, DISPLAY=os.fsdecode(settings.get(b'DISPLAY', b':0')))
        self.env.pop('LD_PRELOAD', None)
        self.config=Path(os.fsdecode(settings[b'MANGOHUD_CONFIGFILE']))
        self.original=self.config.read_bytes()
        self.raw.mkdir()
        (self.dest/'gamescope-original.conf').write_bytes(self.original)
        self.old_limit=self.prop()
        (self.dest/'gamescope-original-limit.json').write_text(json.dumps({'fps_limit':self.old_limit}))
        text=self.original.decode()
        lines=[s for s in text.splitlines() if not s.startswith(('output_folder=','log_interval=','log_duration=','autostart_log='))]
        self.config.write_text('\n'.join(lines)+f'\noutput_folder={self.raw}\nlog_interval=0\nlog_duration={self.duration}\nautostart_log=1\n')
        if self.limit is not None:self.set_limit(self.limit)
        self.restarted=True
        subprocess.run(['systemctl','--user','restart','gamescope-mangoapp.service'],env=self.env,check=True,timeout=15)
        time.sleep(2)
        state=subprocess.check_output(['xprop','-root','GAMESCOPE_FPS_LIMIT','GAMESCOPE_DISPLAY_REFRESH_RATE_FEEDBACK'],env=self.env,text=True,timeout=5)
        (self.dest/'gamescope-display.txt').write_text(state)

    def start(self):
        (self.dest/'gamescope-start.json').write_text(json.dumps({'capture_start_monotonic':time.monotonic(),'mode':'mangoapp autostart after service restart','duration_s':self.duration}))

    def close(self):
        try:
            if self.old_limit is not None and self.limit is not None:self.set_limit(self.old_limit)
        finally:
            if self.config and self.original is not None:self.config.write_bytes(self.original)
            if self.restarted:
                subprocess.run(['systemctl','--user','restart','gamescope-mangoapp.service'],env=self.env,check=True,timeout=15)
                self.restarted=False
