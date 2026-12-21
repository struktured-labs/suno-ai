import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from check_run import measure


class TestRun(unittest.TestCase):
    def test_alignment_and_held_note(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'run.wav'
            notes = [60, 67, 72, 64] * 2
            t = np.arange(1600) / 16000
            def tone(p):
                return .5 * np.sin(2 * np.pi * 440 * 2**((p-69)/12) * t)
            sf.write(path, np.concatenate([tone(60)] + list(map(tone, notes))), 16000)
            good, _ = measure(path, .1, .1, notes)
            early, _ = measure(path, 0, .1, notes)
            self.assertGreater(good.min(), .95)
            self.assertLess(early.mean(), .3)
            with self.assertRaises(ValueError):
                measure(path, .2, .1, notes)
            sf.write(path, np.tile(tone(60), len(notes)), 16000)
            held, _ = measure(path, 0, .1, notes)
            self.assertLess(held.mean(), .4)


if __name__ == '__main__':
    unittest.main()
