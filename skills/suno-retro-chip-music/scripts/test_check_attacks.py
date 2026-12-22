import io
import unittest

import numpy as np

from check_attacks import review, row_times


class Attacks(unittest.TestCase):
    def setUp(self):
        self.rows = np.array([[50, 0, 0, 0], [1, 0, 0, 0], [234, 0, 0, 129], [0, 0, 0, 0]])
        self.times = np.arange(5) * .1
        self.audio = np.full((400, 2), .1)

    def test_kick_with_steady_lead(self):
        mix = self.audio.copy()
        mix[200:] *= 2
        result = review(self.rows, self.times, (mix, 1000), (self.audio, 1000))
        self.assertEqual(result["lead"]["attacks"], 2)
        self.assertEqual(result["counter"]["attacks"], 0)
        self.assertEqual(result["lead"]["jumps"], [
            dict(row=2, seconds=.2, mix_db=6.02, voice_db=0, drums=[0, 1])])

    def test_quiet_pulse_under_full_mix(self):
        split = self.audio.copy()
        split[200:, 0] = 0
        result = review(self.rows, self.times, (self.audio, 1000), (split, 1000))
        self.assertEqual(result["lead"]["quiet_rows"], [2])
        self.assertEqual(result["lead"]["jumps"][0]["mix_db"], 0)

    def test_truncated_audio(self):
        with self.assertRaises(ValueError):
            review(self.rows, self.times, (self.audio[:250], 1000), (self.audio, 1000))

    def test_variable_frames_and_wrap(self):
        log = "frame,song_row\n0,1\n1,1\n3,2\n8,0\n11,1\n"
        np.testing.assert_allclose(row_times(io.StringIO(log), 3) * 59.7275, [0, 2, 7, 10])
        with self.assertRaises(ValueError):
            row_times(io.StringIO(log), 4)
