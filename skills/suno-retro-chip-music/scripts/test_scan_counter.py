import copy
import unittest
from unittest.mock import patch, mock_open

import numpy as np

import scan_counter as sc


class CounterTests(unittest.TestCase):
    def setUp(self):
        # A soft, articulated lead. The E heard two sixteenths earlier
        # still rings under the G, but only G has a new source onset.
        self.rows = np.zeros((24, 4), dtype=int)
        self.lead = np.array([73, 76, 73, 79, 73, 76, 73, 78, 71, 75, 73, 69])
        self.rows[::2, 0] = self.lead - 22 + 56 + 128
        self.rows[1::2, 0] = 1
        self.rows[6:8, 1] = [76-22, 1]
        self.time = np.arange(25)*.05
        self.starts = {p: self.time[:-1:2][self.lead == p]+.115 for p in self.lead}
        self.entry = dict(slug='solo', score='score', take='take', melodic_midi=['synth'],
                          versions={k: dict(frames='file', pulses=k) for k in ('normal', 'low')})

    def render(self):
        sr = 12000
        x = np.sin(np.arange(14400)*2*np.pi*659/sr) * .05
        def capture(key, **kwargs):
            a = x[:12600] if key == 'low' else x
            return np.column_stack((a, a)), sr
        with patch('numpy.load', return_value=self.rows), patch('builtins.open', mock_open()), \
                patch.object(sc, 'mono', return_value=(x, sr)), \
                patch.object(sc, 'midi_starts', return_value=self.starts), \
                patch.object(sc, 'row_times', side_effect=[self.time, self.time*.875]), \
                patch.object(sc.sf, 'read', side_effect=capture):
            return sc.run([self.entry])['solo']

    def test_solo_g_and_true_duet(self):
        old = self.render()
        flag, = old['flags']
        self.assertEqual((flag['row'], flag['lead'], flag['counter']), (6, 79, 76))
        self.assertTrue(flag['recent_lead'])
        self.assertEqual(flag['nearest_ms'], 200)
        self.assertAlmostEqual(flag['captures']['low']['sec'], .263, delta=.001)
        self.starts[76] = np.sort(np.append(self.starts[76], .415))
        self.assertEqual(self.render()['flags'], [])
        self.rows[6:8, 1] = 0
        self.assertEqual(self.render()['candidates'], 0)

    def test_gap_hold_and_no_midi(self):
        self.rows[6:8, 1] = [0, 75-22]
        self.starts = {}
        f, = self.render()['flags']
        self.assertEqual((f['kind'], f['evidence']), ('between', 'audio_only'))
        self.rows[7, 0] = 0
        self.assertEqual(self.render()['flags'][0]['kind'], 'in_rest')
        self.rows[6:8, 1] = [61-22, 1]
        self.assertEqual(self.render()['flags'], [])

    def test_ambiguous_clock_and_repeated_pedal(self):
        self.lead[:] = 73
        _, at = sc.alignment({73: np.arange(30)*.1}, self.lead, self.time[:12])
        self.assertFalse(at(5)[1])
        self.rows[[2, 4], 1] = 76-22
        self.assertTrue(sc.pedal(sc.pitches(self.rows), self.time, 6))

    def test_regression_and_lost_coverage(self):
        now = {'frost': self.render()}
        old = copy.deepcopy(now)
        old['frost']['flags'].clear()
        sc.compare(now, old)
        self.assertEqual(now['frost']['new_rows'], [6])
        old['frost']['versions'] = ['normal']
        with self.assertRaises(ValueError):
            sc.compare(now, old)

    def test_reviewed_gaps_are_exact_commands(self):
        self.rows[6:8, 1] = [0, 0]
        self.entry['counter_gaps'] = [[6, 0], [7, 0]]
        old = self.render()
        for command in (1, 54):
            self.rows[6, 1] = command
            with self.assertRaisesRegex(ValueError, 'row 6: protected CH1 rest'):
                self.render()
        self.entry['counter_gaps'] = []
        with self.assertRaisesRegex(ValueError, 'lost protected gaps'):
            sc.compare({'solo': self.render()}, {'solo': old})

    def test_octave_folds_and_capture_threshold(self):
        flag, = self.render()['flags']
        flag.update(kind='in_rest', stem_db=[-31, -2])
        self.assertEqual(sc.priority(flag), 'context')
        flag['stem_db'] = [-31, -24]
        self.assertEqual(sc.priority(flag), 'listen_first')
        flag['captures']['low']['pitch_db'] = -65
        self.assertEqual(sc.priority(flag), 'check_capture')

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            sc.run([])
        for bad in [np.zeros((3, 3)), np.full((3, 4), 127), np.full((2, 4), -1)]:
            with self.assertRaises(ValueError):
                sc.pitches(bad)
