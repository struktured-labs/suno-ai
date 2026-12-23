import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import suno_chip_v5_arranger as v5
from scored_expression import expression


class ArrangerTests(unittest.TestCase):
    def test_track_selection_fails_before_writing(self):
        for args in ([], ["--tracks"], ["--tracks", "mire_sovereign", "blood_hydra"],
                     ["--all", "--tracks", "mire_sovereign"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["v5", *args]), \
                    patch.object(v5, "arrange_track") as arrange, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as err:
                    v5.main()
                self.assertEqual(err.exception.code, 2)
                arrange.assert_not_called()

    def test_midi_units(self):
        self.assertAlmostEqual(v5.velocity(dict(velocity=90), .5), 90/127)
        self.assertAlmostEqual(v5.velocity(dict(velocity=1), .5), 1/127)
        self.assertAlmostEqual(v5.velocity(dict(velocity=.65), .5), .65)
        with self.assertRaises(ValueError):
            v5.velocity(dict(velocity=128), .5)

    def test_chord_velocity_and_sustain(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            cfg = dict(v5.ALL_TRACKS[0], midi_dir=tmp, v3_ir=str(d/'ir'), v3_cal=str(d/'cal'))
            (d/'cal').write_text('{}')
            mid = d/'Demo (Synth).mid'
            mid.touch()
            mid.with_suffix('.mp3').touch()
            ir = dict(grid=dict(bpm=150, t0=0, rows_per_beat=8, beats_per_bar=4),
                      rows=32, duration=1.6, bar_gain=[1.], bar_style=[128], drums=[],
                      lead=[dict(row=0, length=8, midi=60, artic=True),
                            dict(row=8, length=4, midi=64, artic=False)],
                      counter=[dict(row=i, length=4, midi=50+i) for i in (0, 4, 8)])
            (d/'ir').write_text(json.dumps(ir))
            # A much louder chord tone continues after the second lead note.
            midi = [dict(t=0, end=.4, midi=60, vel=30),
                    dict(t=.4, end=.6, midi=64, vel=90)] + [
                        dict(t=0, end=1.6, midi=p, vel=127) for p in range(70, 76)]
            with patch.object(v5, 'read_midi_notes', return_value=midi), \
                    patch.object(v5, 'decode_mono_rms_per_row', return_value=np.ones(32)):
                v5.arrange_track(cfg, d)
            result = json.loads((d/(cfg['slug']+'.ir.json')).read_text())
            self.assertFalse(result['lead'][0]['artic'])
            self.assertEqual(result['lead'][1]['length'], 4)
            self.assertEqual(result['row_expr'][0] >> 5, 1)
            self.assertEqual(result['counter'], ir['counter'])
            self.assertEqual(result['bar_arp'], [0])

    def test_chord_change_during_scored_hold(self):
        a = np.zeros((16, 4), dtype=int)
        a[0, 0], a[1:, 0] = 50, 1  # MIDI 72 across the bar
        y = np.zeros((16, 92))
        y[:, 72] = 1
        clock = np.arange(17) * .05
        self.assertTrue(expression(a, y, clock)['row_expr'][0] & 16)
        y[8:, 72] = .1
        y[8:, 74] = 1
        self.assertFalse(expression(a, y, clock)['row_expr'][0] & 16)
        y[:] = 0
        self.assertFalse(expression(a, y, clock)['row_expr'][0] & 16)

    def test_scored_triplets_and_protected_runs(self):
        a = np.zeros((33, 4), dtype=np.uint8)
        a[:, 0] = 1
        a[::3, 0] = 50
        a[0, 1], a[1:6, 1] = 38, 1
        a[8, 1] = 42
        snapshot = a.copy()
        y = np.zeros((33, 92))
        y[:, [60, 64, 67]] = 2
        y[:, 72] = np.linspace(1, 2, len(a))
        clock = np.arange(34) * .1
        out = expression(a, y, clock, range(15, 33))
        self.assertTrue(np.array_equal(snapshot, a))
        self.assertEqual(out['bar_arp'], [0x74, 0])
        self.assertEqual(out['row_expr'][0] & 1, 1)
        self.assertEqual(out['row_expr'][8] & 1, 0)
        self.assertFalse(any(out['row_fx'][15:]))
        self.assertEqual(expression(a, y, clock, [0])['bar_arp'], [0, 0])
        with self.assertRaises(ValueError):
            expression(a, y, clock[:-1])
