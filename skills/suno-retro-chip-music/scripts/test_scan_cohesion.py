import unittest
import numpy as np

from pick_highlights import broken_chord, hook, pitches
from scan_cohesion import compare, drum_gaps, phrases


class TestCohesion(unittest.TestCase):
    def setUp(self):
        self.times = {"normal": np.arange(33) * .05, "low": np.arange(33) * .04375}
        self.rows = np.zeros((32, 4), dtype=int)
        self.rows[::16, 3] = 129
        self.source = np.zeros((16, 92))
        self.source[:, 70] = 1.

    def gaps(self, env):
        return list(drum_gaps(self.rows, self.times, env, .01, 0,
                              {key: np.zeros(32) for key in self.times}))

    def test_silent_break_and_truncated_tail(self):
        self.assertFalse(self.gaps(np.zeros(160)))
        self.assertFalse(self.gaps(np.ones(25)))

    def test_kit_and_hat_only(self):
        self.rows[4:16:4, 3] = 137
        out = self.gaps(np.ones(160))
        self.assertEqual({f["kind"] for f in out}, {"kick_snare_gap", "drum_gap"})
        self.assertEqual(out[0]["times"]["low"], [.7, 1.4])

    def test_ignore_bass_break(self):
        result = phrases(self.source, self.source * 0, self.source,
                         np.zeros((32, 2)), self.times, 2)
        self.assertFalse(list(result))

    def test_lost_voice_and_harmony(self):
        result = phrases(self.source, self.source, np.roll(self.source, 5, axis=1),
                         np.zeros((32, 2)), self.times, 2)
        self.assertEqual({f["kind"] for f in result}, {"pulse_gap", "harmony"})

    def test_octave_support(self):
        result = phrases(self.source, self.source, np.roll(self.source, 12, axis=1),
                         np.ones((32, 2)), self.times, 2)
        self.assertFalse(list(result))

    def test_baseline_coverage(self):
        old = dict(rows=32, step=2, versions=["normal", "low"], separated=True, flags=[])
        new = dict(old, flags=[dict(kind="drum_gap", rows=[0, 16])])
        compare({"a": new}, {"a": old})
        self.assertEqual(new["new"], new["flags"])
        with self.assertRaises(ValueError):
            compare({"a": dict(new, versions=["normal"])}, {"a": old})

    def test_phrase_candidates(self):
        np.testing.assert_array_equal(pitches(np.array([50, 1, 0, 234])), [72, 72, 0, 72])
        self.assertGreater(broken_chord(np.tile([60, 64, 67, 64], 4)), .9)
        self.assertEqual(broken_chord(np.tile([60, 72], 8)), 0)
        self.assertGreater(hook(np.tile([60, 62, 64, 67, 69, 72], 3)), 0)
        self.assertEqual(hook(np.full(16, 72)), 0)
