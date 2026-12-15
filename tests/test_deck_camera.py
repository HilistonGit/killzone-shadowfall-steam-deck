import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import deck_camera as camera


def matrix(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [c, 0, s, 0, 0, 1, 0, 0, -s, 0, c, 0]


class CameraTests(unittest.TestCase):
    def test_marker_time(self):
        old = 'BenchFlight marker observed after 2.224 s\nBenchFlight capture origin ts_us=47234624526\n'
        new = 'BenchFlight marker delay 2.224 s\nBenchFlight capture origin ts_us=47232400994\n'
        self.assertEqual(camera.flight_origins_us(old), [47232400526])
        self.assertEqual(camera.flight_origins_us(new), [47232400994])
        self.assertEqual(camera.flight_origins_us('BenchFlight capture origin ts_us=111'), [111])
        self.assertEqual(camera.flight_origins_us(''), [])
        with self.assertRaises(ValueError):
            camera.flight_origins_us(old + old)

    def test_wraparound_angle(self):
        self.assertAlmostEqual(camera.yaw_error(matrix(179), matrix(-179)), 2)

    def test_closed_loop_converges_and_rejects_wrong_position(self):
        scratch = Path(__file__).resolve().parents[1] / 'work/benchmark-tests'
        scratch.mkdir(parents=True, exist_ok=True)
        angle = [0.0]
        def pulse(tokens, duration):
            angle[0] += (int(tokens.split('=')[1])-128)/32 * 40 * duration
        with tempfile.TemporaryDirectory(dir=scratch) as folder, \
             patch.object(camera, 'pose', side_effect=lambda *_: matrix(angle[0])), \
             patch.object(camera.time, 'sleep'):
            actual = camera.align(Path(folder), Mock(), matrix(55), pulse)
            self.assertLess(abs(camera.yaw_error(actual, matrix(55))), .25)
            wrong = matrix(55)
            wrong[3] = 10
            with self.assertRaises(RuntimeError):
                camera.align(Path(folder), Mock(), wrong, pulse)

    def test_flight_rejects_insufficient_coverage(self):
        log = 'BenchFlight capture origin ts_us=1\nBenchFlight started\n'
        log += 'BenchFlight pose elapsed=2 xyz=0,0,0 heading=0\n'
        log += 'BenchFlight pose elapsed=3 xyz=80,0,0 heading=0\n'
        log += 'BenchFlight pose elapsed=4 xyz=0,0,0 heading=0\nBenchFlight finished\n'
        result=camera.validate_flight(log,'2,2,1,0,0,0,80',{'min_displacement':70,'min_path_length':150})
        self.assertEqual(result['path_length'],160)
        with self.assertRaises(RuntimeError):
            camera.validate_flight(log,'2,2,1,0,0,0,80',{'min_path_length':1800})

    def test_flight_requires_horizontal_and_vertical_look(self):
        log='BenchFlight started\n'
        for t,x,h,p in [(2,0,-3,-.65),(3,80,0,.35),(4,0,3,0)]:
            log+=f'BenchFlight pose elapsed={t} xyz={x},0,0 heading={h} pitch={p}\n'
        log+='BenchFlight finished\n'
        result=camera.validate_flight(log,'2,2,1,0,0,0,80',{'min_heading_span':5.5,'min_pitch_span':.8})
        self.assertEqual(result['heading_span'],6)
        with self.assertRaises(RuntimeError):
            camera.validate_flight(log,'2,2,1,0,0,0,80',{'min_pitch_span':1.5})
