"""Review possible extra pulse attacks in fast passages. Never rewrite a score."""
import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from check_attacks import row_times
from scan_cohesion import mono


def pitches(rows):
    """Decode pulses only. 0 = rest, 1 = hold. Soft and staccato are independent."""
    if (rows.ndim != 2 or rows.shape[1] != 4 or len(rows) < 2
            or not np.issubdtype(rows.dtype, np.integer) or rows.min() < 0 or rows.max() > 255):
        raise ValueError("expected a nonempty N x 4 byte score")
    c = rows[:, :2].astype(int) & 127
    if np.any(((c > 1) & (c < 14)) | (c > 125)):
        raise ValueError("pulse pitch outside MIDI 36..91")
    return np.where(c < 2, c, c + 22 - 56 * (c >= 70))


def midi_starts(paths):
    """Use the note-on time in seconds, including tempo changes. No sustain expansion."""
    import mido
    starts = {}
    for path in paths:
        t = 0.
        for msg in mido.MidiFile(path):
            t += msg.time
            if msg.type == 'note_on' and msg.velocity and msg.channel != 9:
                starts.setdefault(msg.note, []).append(t)
    if not starts:
        raise ValueError("no pitched MIDI onsets")
    return {n: np.unique(v) for n, v in starts.items()}


def nearest(starts, pitch, t):
    hits = starts.get(pitch, ())
    k = np.searchsorted(hits, t)
    return min((abs(s - t) for s in hits[max(0, k-1):k+1]), default=np.inf)


def alignment(starts, lead, t):
    """Fit only CH2 attacks. Repeated arpeggios can alias a whole beat away.

    Score at most one vote per anchor. Prefer a phrase-local offset when
    enough anchors distinguish it from the track-wide offset. Ties and
    weak fits cannot establish that a MIDI attack is missing.
    """
    anchors = np.flatnonzero(lead > 1)
    grid = np.arange(-200, 201) * .005
    votes = np.zeros((len(anchors), len(grid)))
    for pitch, hits in starts.items():
        idx = np.flatnonzero(lead[anchors] == pitch)
        targets = t[anchors[idx], None] + grid
        k = np.searchsorted(hits, targets)
        distance = np.minimum(abs(hits[np.maximum(0, k-1)] - targets),
                              abs(hits[np.minimum(len(hits)-1, k)] - targets))
        votes[idx] = np.exp(-.5 * (distance / .018)**2)
    global_idx = int(votes.sum(axis=0).argmax()) if votes.any() else len(grid)//2

    def at(row):
        near = np.abs(t[anchors]-t[row]) < 1.6
        local = votes[near].sum(axis=0)
        best = int(local.argmax())
        runner_up = local[np.abs(grid-grid[best]) > .065].max()
        reliable = (near.sum() >= 5 and local[best] >= .5 * near.sum()
                    and local[best] - runner_up >= 1.2 and best not in (0, len(grid)-1))
        return float(grid[best if reliable else global_idx]), bool(reliable)

    return float(grid[global_idx]), at


def pedal(notes, t, row):
    """Repeated same-register support is much less like an isolated intrusion."""
    idx = np.flatnonzero((notes[:, 1] == notes[row, 1]) & (abs(t[:-1]-t[row]) <= .5))
    return len(idx) >= 3 and np.min(np.diff(t[idx])) <= .22


def candidates(notes, t):
    """Find short, high CH1 attacks between or on fast CH2 notes."""
    lead, counter = notes.T
    onsets = np.flatnonzero(lead > 1)
    for r in np.flatnonzero(counter > 1):
        end = r + 1
        while end < len(notes) and counter[end] == 1:
            end += 1
        if t[end] - t[r] > .165 or counter[r] < 60:
            continue
        k = np.searchsorted(onsets, r, side='right')
        if not k:
            continue
        last = onsets[k-1]
        if t[r] - t[last] > .15 or abs(lead[last] - counter[r]) > 7:
            continue
        nearby = onsets[np.abs(t[onsets] - t[r]) < .36]
        if len(nearby) < 4 or len(set(lead[nearby])) < 2:
            continue
        if lead[last] == counter[r] and last == r:
            continue  # unison doubling is a different mixing question
        echo = any(lead[i] == counter[r] and 0 < t[r]-t[i] <= .235 for i in nearby)
        kind = 'together' if last == r else 'in_rest' if lead[r] == 0 else 'between'
        yield int(r), int(end), int(last), kind, echo


def level(x):
    return float(10*np.log10(np.mean(x.astype(float)**2) + 1e-12))


def tone(x, rate, start, end, pitch):
    """Windowed amplitude at one pitch. A peak by itself cannot prove an attack."""
    y = x[round(rate*start):round(rate*end)]
    if len(y) < .022*rate:
        raise ValueError("incomplete pitch window")
    f = 440 * 2**((pitch-69)/12)
    signal = (y-y.mean()) * np.hanning(len(y))
    amp = abs(signal @ np.exp(-2j*np.pi*f*np.arange(len(y))/rate)) * 4 / len(y)
    return round(float(20*np.log10(amp + 1e-9)), 1)


def priority(flag):
    """Triage only. Never infer deletion from absent MIDI or a quiet spectral bin."""
    if any(x['pitch_db'] < -53 for x in flag['captures'].values()):
        return 'check_capture'
    start, tail = flag['source_db']
    stem = flag['stem_db']
    if stem is not None:
        exact, octave = stem
        if exact >= -5 or octave >= -6:
            return 'context'
    if flag['kind'] == 'in_rest':
        if max(start, tail) < -43 or flag['evidence'] == 'midi':
            return 'listen_first'
    if flag['kind'] == 'between' and flag['evidence'] == 'midi':
        if max(start, tail) < -40 or max(start, tail) < flag['lead_db'] - 10:
            return 'listen_first'
    if flag['recent_lead'] and flag['evidence'] == 'midi' and start - tail >= 4:
        return 'listen_first'
    return 'review'


def check_gaps(rows, gaps):
    """Enforce reviewed raw CH1 commands before trusting any spectral heuristics."""
    seen = set()
    for row, command in gaps:
        if (type(row) is not int or not 0 <= row < len(rows) or row in seen
                or type(command) is not int or command not in (0, 1)):
            raise ValueError("expected distinct [row, rest=0 or hold=1] pairs")
        seen.add(row)
        if rows[row, 1] != command:
            action = "hold" if command else "rest"
            raise ValueError(f"row {row}: protected CH1 {action} replaced")


def scan(entry):
    rows = np.load(entry['score'], allow_pickle=False)
    notes = pitches(rows)
    gaps = entry.get('counter_gaps', [])
    check_gaps(rows, gaps)
    clocks = {}
    for key, capture in entry['versions'].items():
        with open(capture['frames']) as f:
            clocks[key] = row_times(f, len(rows))
    if 'normal' not in clocks:
        raise ValueError("a normal-speed clock is required for the source")
    t = clocks['normal']
    audio, rate = mono(entry['take'])
    off = entry.get('offset', 0.)
    if not np.isfinite(off) or off < 0 or len(audio)/rate < t[-1]+off-1.5:
        raise ValueError("check source time offset or duration")
    starts = midi_starts(entry['melodic_midi']) if 'melodic_midi' in entry else {}
    lag, at = alignment(starts, notes[:, 0], t)
    lead = np.flatnonzero(notes[:, 0] > 1)
    tol = min(.033, .6 * np.median(np.diff(t)))
    matches = np.array([nearest(starts, notes[r, 0], t[r]+lag) <= tol for r in lead])
    stem = None
    if 'stem' in entry:
        stem = np.load(entry['stem'], allow_pickle=False)
        if (stem.ndim != 2 or len(stem) != len(rows) or stem.shape[1] < 92
                or not np.isfinite(stem).all() or stem.min() < 0):
            raise ValueError("expected aligned nonnegative MIDI strengths for every row")
    flags = []
    unscored = []
    checked = 0
    for r, end, last, kind, echo in candidates(notes, t):
        checked += 1
        p = int(notes[r, 1])
        shift, local = at(r)
        delta = nearest(starts, p, t[r]+shift)
        if local and delta <= tol:
            continue  # another instrument really does strike this pitch
        s = t[r]+off
        # Prefer local evidence across a full onset. Keep early-only source
        # energy separate from the later reading (e.g. a fading prior E5).
        span = min(.1, t[end]-t[r])
        if s+span > len(audio)/rate:
            unscored.append(r)
            continue
        early = tone(audio, rate, s, s+min(span, .048), p)
        late = tone(audio, rate, s+max(0, span-.048), s+span, p)
        ref = int(notes[last, 0])
        ref_db = tone(audio, rate, t[last]+off, t[last]+off+.048, ref)
        # Repeated high support notes can be deliberate. Require a recent
        # lead echo, a tail, or a weak pitch before flagging a simultaneous hit.
        if kind == 'together' and not echo and early-late < 7 and early >= ref_db-12:
            continue
        if kind == 'together' and pedal(notes, t, r):
            continue
        relative = None
        if stem is not None:
            power = stem[r]
            peak = power[48:92].max()
            if peak > 0:
                # Deliberate octave folds can be much stronger than the written note.
                octaves = [power[i] for i in (p-12, p+12) if i < len(power)]
                relative = [round(float(20*np.log10(max(1e-6, v / peak))), 1)
                            for v in (power[p], max(octaves))]
        flags.append(dict(row=r, stem_db=relative, local_offset=shift if local else None,
                          lead=ref, counter=p, kind=kind, recent_lead=echo,
                          evidence='midi' if local else 'audio_only',
                          nearest_ms=None if not local or not np.isfinite(delta) else round(float(delta*1000)),
                          source_db=[early, late], lead_db=ref_db, captures={}))
    for key, capture in entry['versions'].items():
        x, sr = sf.read(capture['pulses'], always_2d=True, dtype='float32')
        clock = clocks[key]
        if x.shape[1] != 2 or abs(len(x)/sr-clock[-1]) > .05 or not np.isfinite(x).all():
            raise ValueError(f"{key}: expected complete CH2-left, CH1-right loop")
        for f in flags:
            r = f['row']
            s = clock[r]
            stop = min(s+.039, clock[r+1])
            y = x[round((s+.003)*sr):round(stop*sr)]
            if len(y) < .022*sr:
                raise ValueError("insufficient pulse samples")
            f['captures'][key] = dict(sec=round(float(s), 3), lead_db=round(level(y[:, 0]), 1),
                                      counter_db=round(level(y[:, 1]), 1),
                                      pitch_db=tone(y[:, 1], sr, 0, len(y)/sr, f['counter']))
    for f in flags:
        f['priority'] = priority(f)
    return dict(rows=len(rows), versions=sorted(clocks), counter_gaps=sorted(gaps),
                has_stem=stem is not None, attacks=int((notes[:, 1] > 1).sum()),
                candidates=checked, outside_source=unscored, lead_anchors=len(lead), matched=int(matches.sum()),
                midi_offset=round(lag, 4) if starts else None, flags=flags)


def compare(report, baseline):
    """Compare musical events, never round playback timestamps into buckets."""
    if report.keys() != baseline.keys():
        raise ValueError("track inventory changed")
    for slug, track in report.items():
        old = baseline[slug]
        for field in ('versions', 'rows'):
            if track[field] != old[field]:
                raise ValueError(f"{slug}: {field} changed")
        if not set(map(tuple, old['counter_gaps'])).issubset(map(tuple, track['counter_gaps'])):
            raise ValueError(f"{slug}: lost protected gaps")
        if old['has_stem'] and not track['has_stem']:
            raise ValueError(f"{slug}: lost stem coverage")
        if set(track['outside_source']) - set(old['outside_source']):
            raise ValueError(f"{slug}: lost source coverage")
        if old['midi_offset'] is not None and track['midi_offset'] is None:
            raise ValueError(f"{slug}: lost MIDI coverage")
        def identity(f):
            return f['row'], f['lead'], f['counter'], f['kind']
        prior = {identity(f): f['priority'] for f in old['flags']}
        track['new_rows'] = [f['row'] for f in track['flags'] if identity(f) not in prior or
                             (f['priority'] in ('listen_first', 'check_capture')
                              and prior[identity(f)] != f['priority'])]


def run(entries):
    result = {}
    for entry in entries:
        slug = entry['slug']
        if slug in result:
            raise ValueError(f'duplicate track {slug}')
        try:
            result[slug] = scan(entry)
        except ValueError as exc:
            raise ValueError(f"{slug}: {exc}") from exc
    if not result:
        raise ValueError("empty manifest")
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--fail-on-new', action='store_true')
    args = parser.parse_args()
    if args.fail_on_new and not args.baseline:
        parser.error("--fail-on-new requires --baseline")
    report = run(json.loads(args.manifest.read_text()))
    if args.baseline:
        compare(report, json.loads(args.baseline.read_text()))
    print(json.dumps(report, indent=2, allow_nan=False))
    if args.fail_on_new and any(track['new_rows'] for track in report.values()):
        raise SystemExit(1)
