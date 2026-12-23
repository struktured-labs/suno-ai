"""Expressive v5 for a finished Quintra score, including irregular clocks.

The read-only score is an Nx4 CH2, CH1, CH3, CH4 byte matrix. Strengths
are aligned nonnegative amplitudes indexed [row, MIDI pitch]. Times are
the N+1 row boundaries in seconds. Return unpacked IR expression arrays.
"""
import numpy as np


def expression(rows, strengths, times, protected=(), rows_per_bar=32, lead_volume=15):
    a, y, t = map(np.asarray, (rows, strengths, times))
    n = len(a)
    if (not n or a.shape != (n, 4) or y.ndim != 2 or y.shape[0] != n
            or y.shape[1] < 92 or t.shape != (n + 1,) or not np.all(np.diff(t) > 0)
            or not np.isfinite(t).all() or not np.isfinite(y).all() or np.any(y < 0)
            or not np.issubdtype(a.dtype, np.integer) or a.min() < 0 or a.max() > 255
            or not 8 <= lead_volume <= 15 or rows_per_bar not in (16, 32)):
        raise ValueError("invalid score, amplitude grid, voice or row clock")
    protected = set(protected)
    expr = np.full(n, 0xE8, dtype=int)
    fx = np.zeros(n, dtype=int)
    arp = np.zeros((n + rows_per_bar - 1) // rows_per_bar, dtype=int)
    for lane in (0, 1):
        starts = np.flatnonzero((a[:, lane] & 127) > 1)
        if not len(starts):
            continue
        notes = {}
        for r in starts:
            code = int(a[r, lane]) & 127
            pitch = code + 22 - (56 if code >= 70 else 0)
            if not 36 <= pitch <= 91:
                raise ValueError(f"invalid pulse pitch at row {r}")
            end = r + 1
            while end < n and a[end, lane] == 1:
                end += 1
            strength = y[r:min(r + 2, end), pitch].max()
            notes[r] = (pitch, t[end] - t[r], strength, end)
        lo, hi = np.percentile([v[2] for v in notes.values()], [20, 85])
        previous = last_fx = -10.0
        prior = None
        for r, (pitch, duration, strength, end) in notes.items():
            detached = bool(a[r, lane] & 128)
            soft = (a[r, lane] & 127) >= 70
            # Soft lead and counter codes cost two and three levels. Limit jumps AFTER
            # that adjustment, then encode the unadjusted volume.
            attenuation = (2 + lane) * soft
            delta = 0 if hi <= lo else int(strength >= hi) - int(strength <= lo)
            # A quiet, soft counter can round down to one envelope unit.
            # Keep its existing attack so it survives the first APU step.
            if lane and soft:
                delta = max(0, delta)
            base = lead_volume if lane == 0 else 9
            target = min(15 if not lane else 12, base + delta) - attenuation
            if prior is not None and t[r] - previous < .35:
                target = max(prior - 2, min(prior + 2, target))
            idx = int(np.clip(target + attenuation - (5 if lane else 8), 0, 7))
            prior = idx + (5 if lane else 8) - attenuation
            # A scored hold can outlast the actual melody. Only disable decay
            # when the same pitch remains prominent through the tail.
            local = y[r:end]
            present = local[:, pitch] > np.maximum(1e-6, .55 * local[:, 54:92].max(axis=1))
            sustain = (not detached and duration >= (.52 if lane else .36)
                       and present.mean() >= .8 and present[len(present)//2:].mean() >= .8)
            if lane == 0:
                expr[r] = (expr[r] & 15) | (idx << 5) | (16 * sustain)
                if (not detached and not soft and r not in protected and duration >= .19
                        and t[r] - last_fx >= .65 and strength > lo and hi > lo):
                    # Keep short runs and weak entries on their original pitch.
                    if duration >= .38 and t[r] - previous >= .35 and pitch >= 50:
                        fx[r] = 2
                    elif strength >= hi or t[r] - previous > .45 or (r % rows_per_bar == 0 and duration >= .35):
                        fx[r] = 1
                    if fx[r]:
                        last_fx = t[r]
            else:
                expr[r] = (expr[r] & 240) | (idx << 1) | int(sustain)
            previous = t[r]
        if lane != 1:
            continue
        for bar in range(len(arp)):
            start = bar * rows_per_bar
            stop = min(n, start + rows_per_bar)
            onsets = [r for r in starts if start <= r < stop and not a[r, 1] & 128
                      and notes[r][1] >= .19]
            if (not onsets or len(onsets) > 4
                    or len({notes[r][0] % 12 for r in onsets}) != 1
                    or any(r in protected for r in onsets)):
                continue
            # Only use a triad heard in the stems, rotated to the scored root.
            root = notes[onsets[0]][0] % 12
            energy = np.array([y[start:stop, 36 + (root + i) % 12:92:12].sum()
                               for i in range(12)])
            triad = sorted(np.argsort(energy)[-3:])
            if (triad in ([0, 3, 7], [0, 4, 7], [0, 3, 8], [0, 4, 9],
                          [0, 5, 8], [0, 5, 9]) and min(energy[triad]) > .15 * max(energy)):
                arp[bar] = triad[1] | (triad[2] << 4)
                for r in onsets:
                    expr[r] = (expr[r] & 240) | 5
    return dict(row_expr=expr.tolist(), row_fx=fx.tolist(), bar_arp=arp.tolist())
