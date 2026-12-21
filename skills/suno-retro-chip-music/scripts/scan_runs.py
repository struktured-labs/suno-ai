"""Find fast melodic runs that lose pitch changes or note separation in a render."""
import argparse
import json
import sys

import numpy as np
import soundfile as sf

from check_run import measure, pulse_profile


def lost_motion(take, cart):
    """Find short moving figures covered by a sustained upper voice."""
    source = take[:, 60:89]
    target = cart[:, 60:89]
    melody = source.argmax(axis=1) + 60
    rendered = target.argmax(axis=1) + 60
    clear = source.max(axis=1) >= .45 * np.maximum(take.max(axis=1), 1e-8)
    best, strength = None, 0
    for i in range(len(take) - 7):
        a = melody[i:i + 8]
        b = rendered[i:i + 8]
        if (clear[i:i + 8].sum() >= 6 and len(set(a)) >= 3
                and np.count_nonzero(np.diff(a)) >= 6
                and np.count_nonzero(np.diff(b)) <= 2
                and np.count_nonzero(a % 12 == b % 12) <= 3):
            score = clear[i:i + 8].sum() + np.count_nonzero(np.diff(a))
            if score > strength:
                best, strength = i, score
    return best


def inspect(source, render, step, start, offset, ratio, delay, count):
    # Use the same measurement window in both recordings, in musical time.
    _, take = measure(source, offset + start, step, [60] * count)
    _, cart = measure(render, delay + start * ratio, step * ratio, [60] * count)
    # Limit the search to a melodic register. Lower octaves can be intentional.
    melody = take[:, 60:89]
    pitches = melody.argmax(axis=1) + 60
    strongest = melody.max(axis=1)
    confident = strongest >= .70 * np.maximum(take.max(axis=1), 1e-8)
    moving = (np.diff(pitches) != 0) & confident[:-1] & confident[1:]
    motion = lost_motion(take, cart)
    if motion is None and (moving.sum() < count // 2 or len(set(pitches[confident])) < 3):
        return None
    rows = np.arange(count)
    present = np.maximum(cart[rows, pitches], cart[rows, pitches - 12])
    present = np.maximum(present, cart[rows, np.minimum(pitches + 12, 88)] *
                         (pitches <= 76))
    weak = (present < .45 * np.maximum(cart.max(axis=1), 1e-8)) & confident
    _, before = pulse_profile(source, offset + start, step, count)
    _, after = pulse_profile(render, delay + start * ratio, step * ratio, count)
    reasons = []
    if weak.sum() >= count * .50:
        reasons.append('weak pitches')
    if before >= 10 and before - after > 7:
        reasons.append('lost separation')
    if motion is not None:
        reasons.append('held over moving phrase')
    return dict(seconds=round(start, 2),
                motion_seconds=None if motion is None else round(start + motion * step, 2),
                weak=int(weak.sum()), slots=count,
                source_db=round(before, 1), render_db=round(after, 1), review=reasons)


def scan(source, render, bpm, offset=0., ratio=1., delay=0., slots=16):
    if not (bpm > 0 and ratio > 0 and slots >= 8):
        raise ValueError('positive tempo and duration ratio and at least eight slots required')
    step = 15 / bpm
    if min(step, step * ratio) < .05:
        raise ValueError('slots must last at least 50 ms')
    source_duration = sf.info(source).duration - offset
    cart_duration = (sf.info(render).duration - delay) / ratio
    duration = min(source_duration, cart_duration)
    first = max(0, int(np.ceil(max(-offset, -delay / ratio) / step)))
    windows = []
    for i in range(first, int(duration / step + 1e-8) - slots + 1, slots // 2):
        record = inspect(source, render, step, i * step, offset, ratio, delay, slots)
        if record is not None:
            windows.append(record)
    flags = [w for w in windows if w['review']]
    # Consolidate overlapping windows so the reviewer gets one cue per passage.
    passages = []
    for w in flags:
        stop = round(w['seconds'] + slots * step, 2)
        if not passages or w['seconds'] > passages[-1]['end'] + .01:
            passages.append(dict(start=w['seconds'], end=stop, worst=w))
        else:
            old = passages[-1]['worst']
            if priority(w) > priority(old):
                passages[-1]['worst'] = w
            passages[-1]['end'] = stop
    passages.sort(key=lambda p: priority(p['worst']), reverse=True)
    return dict(seconds=round(duration, 2), candidates=len(windows),
                motion=[w['motion_seconds'] for w in flags if w['motion_seconds'] is not None],
                flags=[p['worst'] for p in passages],
                ranges=[[p['start'], p['end']] for p in passages])


def priority(w):
    return (len(w['review']), w['weak'], w['source_db'] - w['render_db'])


def compare(current, baseline, step):
    """Keep known warnings visible and catch new holds before group merging."""
    if 'motion' not in baseline:
        raise ValueError('rescan the previous audio with this version')
    return dict(new_holds=[t for t in current['motion']
                           if not any(abs(t - old) <= step * 2 for old in baseline['motion'])],
                truncated=current['seconds'] + step < baseline['seconds'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', help='JSON list of take/render pairs')
    parser.add_argument('--fail-on-review', action='store_true')
    parser.add_argument('--baseline', help='previous scan JSON, same takes and tempos')
    parser.add_argument('--fail-on-new', action='store_true',
                        help='fail for new holds, missing tracks or shortened renders')
    args = parser.parse_args()
    if args.fail_on_new and not args.baseline:
        parser.error('--fail-on-new requires --baseline')
    baseline = None
    if args.baseline:
        with open(args.baseline) as f:
            baseline = json.load(f)
    with open(args.manifest) as f:
        tracks = json.load(f)
    if not tracks:
        parser.error('empty manifest')
    result = {}
    for entry in tracks:
        name = entry['slug']
        if name in result:
            raise ValueError(f'duplicate track {name}')
        result[name] = scan(entry['take'], entry['render'], entry['bpm'],
                            entry.get('offset', 0.), entry.get('ratio', 1.),
                            entry.get('delay', 0.))
        if baseline is not None:
            if name not in baseline:
                parser.error(f'no baseline for {name}')
            result[name].update(compare(result[name], baseline[name], 15 / entry['bpm']))
    if baseline is not None and set(baseline) != set(result):
        parser.error(f'missing tracks: {sorted(set(baseline) - set(result))}')
    print(json.dumps(result, indent=2))
    if args.fail_on_new and any(row['new_holds'] or row['truncated'] for row in result.values()):
        sys.exit(1)
    if args.fail_on_review and any(row['flags'] for row in result.values()):
        sys.exit(1)


if __name__ == '__main__':
    main()
