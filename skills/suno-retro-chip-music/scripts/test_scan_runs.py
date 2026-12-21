import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from scan_runs import scan


class TestSurvey(unittest.TestCase):
    def test_time_and_octave(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / 'take.wav'
            dst = Path(folder) / 'render.wav'
            def run(notes, gate, ratio=1):
                samples = round(1600 * ratio)
                t = np.arange(samples) / 16000
                envelope = np.where(t < gate * t[-1], 1., .15)
                return np.concatenate([.5 * np.sin(2*np.pi*440*2**((p-69)/12)*t)
                                       * envelope for p in notes])
            pitches = [72, 76, 79, 83] * 4
            sf.write(src, np.r_[np.zeros(1600), run(pitches, .65)], 16000)
            sf.write(dst, run([p - 12 for p in pitches], .65, .875), 16000)
            result = scan(src, dst, 150, offset=.1, ratio=.875)
            self.assertEqual(result['candidates'], 1)
            self.assertFalse(result['flags'])
            sf.write(dst, run([72] * 16, 1.), 16000)
            result = scan(src, dst, 150, offset=.1)
            self.assertEqual(result['flags'][0]['review'], ['weak pitches', 'lost separation', 'held over moving phrase'])


    def test_short_figure_over_louder_bass(self):
        from scan_runs import lost_motion
        src = np.zeros((16, 89))
        src[:, 48] = 1.
        src[:, 72] = .4
        src[np.arange(4, 12), [84, 66, 73, 78] * 2] = .6
        held = np.zeros_like(src)
        held[:, 73] = 1.
        self.assertEqual(lost_motion(src, held), 4)
        self.assertIsNone(lost_motion(src, src))
        self.assertIsNone(lost_motion(held, held))


if __name__ == '__main__':
    unittest.main()
