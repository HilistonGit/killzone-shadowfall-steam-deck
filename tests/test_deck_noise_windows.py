import unittest

from tools.deck_visual_noise import native_windows


class BurstTest(unittest.TestCase):
    def test_bracket(self):
        rows = [dict(file=str(i), renderer_filename=f'capture-{i}.png') for i in range(6)]
        manifest = dict(requested=6, saved=6, frames=rows)
        frames = [dict(file=str(i), chapter7_noise_signature=dict(candidate=i in (1, 2, 5)))
                  for i in reversed(range(6))]
        result = native_windows(manifest, frames)
        self.assertTrue(result['complete'])
        a, b = result['windows']
        self.assertEqual((a['before'], a['count'], a['after']), (rows[0], 2, rows[3]))
        self.assertIsNone(b['after'])
        incomplete = native_windows(manifest, [f for f in frames if f['file'] != '2'])
        self.assertFalse(incomplete['complete'])
        self.assertEqual(incomplete['unscored'], ['2'])
        self.assertIsNone(incomplete['windows'][0]['after'])
        rows.append(rows[0])
        with self.assertRaises(ValueError):
            native_windows(manifest, frames)
