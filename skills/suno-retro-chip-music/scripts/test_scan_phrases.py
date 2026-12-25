import copy
import unittest

import numpy as np

from combat_rows import validate
import scan_phrases as sp


class PhraseTests(unittest.TestCase):
    def setUp(self):
        self.v = dict(voice=np.full((16, 2), .01), mix=np.full(16, .01),
                      duration=np.full(16, .05), attack=np.full((16, 2), -20.))
        self.src = self.v['mix'].copy()

    def changes(self):
        return [k for k, *_ in sp.transitions(self.v, self.src, self.v['duration'],
                                               slice(8), slice(8, 16))]

    def test_sustained_jump_vs_accent(self):
        self.v['attack'][8, 0] += 9
        self.assertFalse(self.changes())
        self.v['attack'][9:, 0] += 4
        self.assertEqual(self.changes(), ['lead_step'])
        self.v['mix'][8:] *= 2.5
        self.assertIn('mix_step', self.changes())
        self.src[8:] *= 2.5
        self.assertFalse(self.changes())

    def test_drops_sparse_and_releases(self):
        self.v['attack'][8:, 1] -= 5
        self.assertEqual(self.changes(), ['counter_step'])
        self.v['attack'][10:, 1] = np.nan
        self.assertFalse(self.changes())
        self.v['mix'][8:] = 0
        self.assertFalse(self.changes())

    def test_brightness_requires_both(self):
        self.v.update(upper=self.v['voice']*.03, bright=self.v['mix']*.3)
        self.assertIsNone(sp.sustained(self.v, slice(None)))
        self.v['upper'] *= 10
        self.assertIsNotNone(sp.sustained(self.v, slice(None)))
        self.v['bright'] *= .1
        self.assertIsNone(sp.sustained(self.v, slice(None)))

    def test_holds_claims_locks_and_tails(self):
        notes = np.zeros((16, 2), int)
        notes[:6, 1] = [1, 64, 1, 0, 1, 1]
        self.v['voice'][:, 1] = 0
        low = copy.deepcopy(self.v)
        low['voice'][3, 1] = .01
        busy = np.arange(16) == 6
        free = sp.free_rows(notes, {'normal': self.v, 'low': low}, [(4, 1)], busy)
        self.assertEqual(np.flatnonzero(~free).tolist(), [0, 1, 2, 3, 4, 6])

    def test_missing_voice_requires_two_sources(self):
        notes = np.zeros((16, 2), int)
        notes[:, 0] = 63
        src = np.zeros((16, 92))
        src[:, 68] = 1
        stem = src.copy()
        pulses = np.zeros_like(src)
        pulses[:, 63] = 1
        def kinds():
            return {f['kind'] for f in sp.inspect_source(
                src, stem, {'normal': pulses}, notes, notes[:, 1],
                np.ones(16, bool), {'normal': np.arange(17)*.05}, {'normal': self.v})}
        self.assertIn("melody_review", kinds())
        stem[:] = 0
        self.assertFalse(kinds())
        stem[:] = src
        pulses[:, 80] = .5
        self.assertFalse(kinds())

    def test_counter_requires_support_for_both_voices(self):
        notes = np.zeros((16, 2), int)
        notes[:, 0] = 63
        src = np.zeros((16, 92))
        src[:, 68] = 1
        pulse = np.zeros_like(src)
        pulse[:, 63] = 1
        def opportunities():
            return [f for f in sp.inspect_source(
                src, src, {'normal': pulse}, notes, notes[:, 1],
                np.ones(16, bool), {'normal': np.arange(17)*.05}, {'normal': self.v})
                if f['kind'] == 'counter_review']
        self.assertFalse(opportunities())
        src[:, 63] = .6
        self.assertEqual(len(opportunities()), 1)
        self.v['voice'][:, 0] = 0.
        self.assertFalse(opportunities())

    def test_controls_distinguish_soft_commands_from_volume(self):
        score = np.array([[160, 99, 0, 0], [1, 1, 0, 129]])
        values = sp.context(score, np.array([[8, 0x85, 136]]*2), 0, 2)
        self.assertEqual(values["drums"], 1)
        self.assertEqual(values["lead"]["duty"], [2])
        self.assertEqual(values["lead"]["soft"], 0)
        self.assertEqual(values["counter"], dict(attacks=1, soft=1,
                                                  median_volume=9., duty=[0]))

    def test_same_location_changed_severity(self):
        f = dict(rows=[2, 5], pivot=3, kind="lead_step", attack_db=4.)
        old = dict(boss=dict(rows=6, compared_rows=6, speeds=['normal'], flags=[f], combat={}))
        new = copy.deepcopy(old)
        self.assertFalse(sp.compare(new, old))
        new['boss']['flags'][0]['attack_db'] = 6.
        self.assertTrue(sp.compare(new, old))

    def test_verify_wrapped_trace_and_detect_drift(self):
        score = np.array([[40, 1, 0, 129], [1, 90, 0, 0], [1, 1, 0, 0]])
        rows = [dict(row=r, frame=f, score=score[r].tolist(), busy1=int(r == 1),
                     busy4=0, hit1=False, hit4=r == 0) for f, r in enumerate([2, 0, 1])]
        trace = dict(rows=rows)
        counts, busy = validate(trace, score)
        self.assertEqual(counts['ch1'], dict(planned=1, skipped=[1]))
        self.assertTrue(busy[1])
        self.assertEqual(counts['ch4']['skipped'], [])
        for key, value in [('frame', -1), ('score', [0]*4), ('hit1', True), ('row', 0)]:
            bad = copy.deepcopy(trace)
            bad['rows'][-1][key] = value
            with self.assertRaises(ValueError):
                validate(bad, score)
        with self.assertRaises(ValueError):
            validate(dict(rows=rows[:-1]), score)

    def test_baseline_tracks_moved_losses_even_if_total_improves(self):
        c = dict(planned=4, skipped=[1, 2])
        old = dict(boss=dict(rows=6, compared_rows=6, speeds=['normal'], flags=[],
                             combat=dict(fire=dict(ch1=c, ch4=c.copy()))))
        new = copy.deepcopy(old)
        record = new['boss']['combat']['fire']['ch1']
        record['skipped'] = [3]
        self.assertTrue(sp.compare(new, old))
        self.assertEqual(record['recovered'], [1, 2])
        self.assertEqual(record['added_losses'], [3])
        new['boss']['speeds'].append('low')
        with self.assertRaises(ValueError):
            sp.compare(new, old)
