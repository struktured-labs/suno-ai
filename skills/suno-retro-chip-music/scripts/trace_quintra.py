"""Trace Quintra boss row arbitration with the game's PyBoy fixtures.

Run from the pinned game checkout with its scripts and quintra_sitecustomize
on PYTHONPATH. Requires a matching .noi, .sym, .lst and generated headers.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def trace(stage, low, fire, output, limit):
    import test_music as tm
    from quintra_song_index import song_header

    symbols = Path("obj/src/audio/sfx.sym").read_text()
    listing = Path("obj/src/audio/music_fx.lst").read_text()

    def offset(name):
        return int(re.search(r'\b' + name + r'\s+([0-9A-Fa-f]+)', symbols)[1], 16)

    base = tm.addr('_sfx_will_active') - offset('_sfx_will_active')
    if base + offset('_pend_kind') != tm.addr('_pend_kind'):
        raise ValueError("stale sfx symbols")
    busy1, busy4 = [base + offset(f'_ch{ch}_busy_frames') for ch in (1, 4)]
    entry = tm.addr('_music_song_play_row')
    cur = tm.addr('_music_song_cur')
    gain, style, expr = (tm.addr("_music_song_" + key) for key in ("gain", "style", "expr"))
    start = re.search(r'(?m)^\s*([\da-fA-F]+)\s+\d+ _music_song_play_row::', listing)
    delta = entry - int(start[1], 16)
    drum = re.search(r'(?m)^\s*([\da-fA-F]+)\s+\d+ _drum_hit:', listing)
    writes = re.findall(r'(?m)^\s*([\da-fA-F]+) .*ldh\s+\(_NR14_REG', listing[start.end():])
    if len(writes) != 2:
        raise ValueError("recheck the hold and attack writes in music_song_play_row")
    track = 25 if stage == 9 else 9 + stage
    header = song_header(track)
    if header['loop'] != 0:
        raise ValueError("expected a whole-song loop")
    if stage == 9:
        import test_hexa_music as hx
        pb = hx.th.qualified_sanctum()
    else:
        pb, _ = tm.runtime_track(stage, True, keep_emulator=True)
    data = []
    m = pb.memory
    pb.set_emulation_speed(0)

    def row(_):
        if m[tm.MUSIC] == track:
            # Low HP latches at the next group boundary, including Hexa.
            if bool(m[tm.MUSIC_LAYERS] & 0x80) != low:
                if data:
                    raise ValueError("HP layer changed during capture")
                return
            r = ((m[tm.SONG_ROW] | m[tm.SONG_ROW + 1] << 8) - 1) % header['rows']
            data.append(dict(row=r, frame=frame, score=list(m[cur:cur + 4]),
                             gain=m[gain], style=m[style], expr=m[expr],
                             busy1=m[busy1], busy4=m[busy4], hit1=False, hit4=False))

    def hit(key):
        if data and m[tm.MUSIC] == track:
            data[-1][key] = True

    try:
        for address, callback, arg in ((entry, row, None),
                                       (delta + int(writes[1], 16), hit, 'hit1'),
                                       (delta + int(drum[1], 16), hit, 'hit4')):
            pb.hook_register(address >> 16, address & 65535, callback, arg)
        if fire:
            pb.button_press("a")
        for frame in range(limit):
            # Same HP and ward fixture as test_boss_frantic_music.
            m[tm.PL + 1], m[tm.PL + 2] = 16, 4 if low else 16
            m[tm.PL + 15], m[tm.PL + 20] = 255, 30
            # Stage 9 can end before the loop under continuous fire. Pin the
            # same encounter phase on both routes once the boss has spawned.
            if stage == 8 and m[tm.EN] == 2 and m[tm.EN + 1] == 15 and m[tm.EN + 23]:
                m[tm.EN + 14] = m[tm.EN + 23]
            pb.tick(1, False)
            if m[tm.MUSIC] != track or len(data) > header['rows']:
                break
    finally:
        pb.stop(save=False)
    # The last row may be in progress at the frame boundary.
    if len(data) < 2:
        raise ValueError(f"no complete rows for {stage}")
    data.pop()
    mode = "low" if low else "normal"
    action = "fire" if fire else "idle"
    result = dict(slug=header['slug'], mode=mode, action=action, rows=data,
                  rom=hashlib.sha256(tm.ROM.read_bytes()).hexdigest())
    path = output / f"{header['slug']}-{mode}-{action}.json"
    path.write_text(json.dumps(result))
    print(path.name, len(data), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", type=int, choices=range(10), required=True)
    parser.add_argument("--frames", type=int, default=14000)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    for low in (False, True):
        for fire in (False, True):
            trace(args.stage, low, fire, args.output, args.frames)
