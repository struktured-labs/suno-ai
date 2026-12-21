import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from check_run import dynamics, measure, pulse_profile


class TestRun(unittest.TestCase):
    def test_pulse_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'pulse.wav'
            tone = .5 * np.sin(2 * np.pi * 600 * np.arange(1600) / 16000)
            for delay in (-.015, .010):
                slot = np.roll(tone * np.repeat([1., .25], 800), round(delay * 16000))
                sf.write(path, np.tile(slot, 12), 16000)
                rise, contrast = pulse_profile(path, 0, .1, 12)
                self.assertAlmostEqual(rise, delay, delta=.005)
                self.assertAlmostEqual(contrast, 12, delta=.5)

    def test_accents_and_fades_ignore_constant_gain(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'notes.wav'
            note = .5 * np.sin(2 * np.pi * 660 * np.arange(1600) / 16000)
            tail = note.copy()
            tail[880:] *= .5
            signal = np.concatenate([note, note * .5, tail])
            sf.write(path, signal, 16000)
            accents, decay = dynamics(path, 0, .1, 3)
            self.assertAlmostEqual(accents[0] - accents[1], 6.02, delta=.05)
            np.testing.assert_allclose(decay, [0, 0, -6.02], atol=.05)
            sf.write(path, signal * .4, 16000)
            np.testing.assert_allclose(dynamics(path, 0, .1, 3), [accents, decay], atol=.01)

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
