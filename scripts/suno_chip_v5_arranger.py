#!/usr/bin/env python3
"""Expressive v5 Upstream Arranger for Retro Console Chiptune (Suno per-stem MIDI + aligned stem audio).

Builds on proven Expressive v4 (audio-guided sustain recovery, per-note velocity row_expr,
slew-rate-limited bar gains, multi-stem CH1 flavor allocation) and adds three Expressive v5 upgrades:
  1. CH2 Pulse Micro-Phrasing (row_fx, 2 bits/row):
     - Bit 0: 2-frame 12.5% duty attack transient flick on accented/phrase-start lead attacks
     - Bit 1: 2-frame pitch scoop (-2st -> -1st -> exact target) on expressive held phrase entries
  2. Real Hardware 30Hz 3-Note Chord Arpeggios on CH1 (bar_arp, 1 byte/bar):
     - Extracts dominant 3-note chord intervals (iv1, iv2) per bar from Suno's polyphonic harmony stems
     - Drives CH1 with hardware frame-stepped 30Hz 3-note arpeggios on genuinely chordal bars while
       preserving pure melodic counter-lines on active melodic bars and keeping CH2 lead upfront.
  3. Expressive CH4 Drum Groove & Fills (from Suno Drums MIDI):
     - Soft ghost snares (snare_ghost) on off-beat 16th subdivisions
     - Pitched-noise descending tom fills (tom_hi -> tom_mid -> tom_lo) at 4-bar/8-bar boundaries
     - Section-downbeat cymbal crashes (crash) with clean 16th-grid locking (0 odd-32nd flams).

Reusable CLI:
  python3 suno_chip_v5_arranger.py --tracks mire_sovereign sun_golem void_lord
  python3 suno_chip_v5_arranger.py --all
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
import numpy as np
import mido

SC = Path.home() / "projects/quintra-artifacts/suno-chip"
BEST = SC / "best-gbc"
MIDI_ROOT = SC / "suno-midi"
V5 = SC / "v5-expressive"

SUNO_MIDI_SHIFT = 0.0315
EXCLUDE_STEMS = {"drums", "bass", "percussion", "fx"}
FLAVOR_BONUS = {
    "guitar": 1.85,
    "strings": 1.80,
    "woodwinds": 1.75,
    "vocals": 1.75,
    "backing vocals": 1.55,
    "brass": 1.45,
    "keyboard": 1.15,
    "synth": 0.90,
}

# Chord templates (iv1, iv2) in semitones above root pitch class (0..11)
CHORD_TEMPLATES = [
    ("min",   (3, 7),  1.05),
    ("maj",   (4, 7),  1.05),
    ("min7",  (3, 10), 0.98),
    ("dom7",  (4, 10), 0.96),
    ("maj7",  (4, 11), 0.95),
    ("sus4",  (5, 7),  0.94),
    ("sus2",  (2, 7),  0.94),
    ("dim",   (3, 6),  0.92),
    ("aug",   (4, 8),  0.90),
    ("pow",   (7, 12), 0.88),
]

ALL_TRACKS = [
    {
        "slug": "crystal_colossus", "dir_slug": "01-crystal-colossus", "track": 9, "slot": 0,
        "title": "Crystal Colossus (Boss 1)", "wave_level": 32,
        "v3_ir": str(BEST / "ir/crystal_colossus.ir.json"),
        "v3_cal": str(BEST / "ir/crystal_colossus.cal.json"),
        "ref": str(BEST / "ir/crystal_colossus.ref.json"),
        "take": str(SC / "originals/boss1_crystal_colossus.wav"),
        "midi_dir": str(MIDI_ROOT / "01-crystal-colossus"),
    },
    {
        "slug": "briar_crown", "dir_slug": "02-briar-crown", "track": 10, "slot": 1,
        "title": "Briar Crown (Boss 2)", "wave_level": 32,
        "v3_ir": str(SC / "briar-suno-midi/render/briar_suno_kbd_s09.ir.json"),
        "v3_cal": str(SC / "briar-suno-midi/render/briar_suno_kbd_s09.cal.json"),
        "ref": str(SC / "briar-suno-midi/render/briar_suno_kbd_s09.ref.json"),
        "take": str(SC / "originals/boss2_briar_crown.wav"),
        "midi_dir": str(SC / "briar-suno-midi"),
    },
    {
        "slug": "kilnback", "dir_slug": "03-kilnback", "track": 11, "slot": 2,
        "title": "Kilnback (Boss 3)", "wave_level": 64,
        "v3_ir": str(BEST / "ir/kilnback.ir.json"),
        "v3_cal": str(BEST / "ir/kilnback.cal.json"),
        "ref": str(BEST / "ir/kilnback.ref.json"),
        "take": str(SC / "originals/boss3_kilnback.wav"),
        "midi_dir": str(MIDI_ROOT / "03-kilnback"),
    },
    {
        "slug": "frost_wyrm", "dir_slug": "04-frost-wyrm", "track": 12, "slot": 3,
        "title": "Frost Wyrm (Boss 4)", "wave_level": 64,
        "v3_ir": str(BEST / "ir/frost_wyrm.ir.json"),
        "v3_cal": str(BEST / "ir/frost_wyrm.cal.json"),
        "ref": str(BEST / "ir/frost_wyrm.ref.json"),
        "take": str(SC / "originals/boss4_frost_wyrm.wav"),
        "midi_dir": str(MIDI_ROOT / "04-frost-wyrm"),
    },
    {
        "slug": "mire_sovereign", "dir_slug": "05-mire-sovereign", "track": 13, "slot": 4,
        "title": "Mire Sovereign (Boss 5)", "wave_level": 64,
        "v3_ir": str(BEST / "ir/mire_sovereign.ir.json"),
        "v3_cal": str(BEST / "ir/mire_sovereign.cal.json"),
        "ref": str(BEST / "ir/mire_sovereign.ref.json"),
        "take": str(SC / "originals/boss5_mire_sovereign.wav"),
        "midi_dir": str(MIDI_ROOT / "05-mire-sovereign"),
    },
    {
        "slug": "shadow_reaper", "dir_slug": "06-shadow-reaper", "track": 14, "slot": 5,
        "title": "Shadow Reaper (Boss 6)", "wave_level": 32,
        "v3_ir": str(BEST / "ir/shadow_reaper.ir.json"),
        "v3_cal": str(BEST / "ir/shadow_reaper.cal.json"),
        "ref": str(BEST / "ir/shadow_reaper.ref.json"),
        "take": str(SC / "originals/boss6_shadow_reaper.wav"),
        "midi_dir": str(MIDI_ROOT / "06-shadow-reaper"),
    },
    {
        "slug": "sun_golem", "dir_slug": "07-sun-golem", "track": 15, "slot": 6,
        "title": "Sun Golem (Boss 7)", "wave_level": 64,
        "v3_ir": str(BEST / "ir/sun_golem.ir.json"),
        "v3_cal": str(BEST / "ir/sun_golem.cal.json"),
        "ref": str(BEST / "ir/sun_golem.ref.json"),
        "take": str(SC / "originals/boss7_sun_golem.wav"),
        "midi_dir": str(MIDI_ROOT / "07-sun-golem"),
    },
    {
        "slug": "void_lord", "dir_slug": "09-void-lord", "track": 17, "slot": 8,
        "title": "Void Lord (Boss 9)", "wave_level": 64,
        "v3_ir": str(BEST / "ir/void_lord.ir.json"),
        "v3_cal": str(BEST / "ir/void_lord.cal.json"),
        "ref": str(BEST / "ir/void_lord.ref.json"),
        "take": str(SC / "originals/boss9_void_lord.wav"),
        "midi_dir": str(MIDI_ROOT / "09-void-lord"),
    },
    {
        "slug": "hexa_dragmar", "dir_slug": "10-hexa-dragmar", "track": 25, "slot": 0x47, "render": "0x47",
        "title": "Hexa-Dragmar (Boss 10)", "wave_level": 32,
        "v3_ir": str(BEST / "ir/hexa_dragmar.ir.json"),
        "v3_cal": str(BEST / "ir/hexa_dragmar.cal.json"),
        "ref": str(BEST / "ir/hexa_dragmar.ref.json"),
        "take": str(SC / "originals/boss10_hexa_dragmar.wav"),
        "midi_dir": str(MIDI_ROOT / "10-hexa-dragmar"),
    },
    {
        "slug": "riftwild_den", "dir_slug": "riftwild-secret-dungeon", "track": 24, "slot": 0x46, "render": "0x46",
        "title": "Riftwild Secret Dungeon", "wave_level": 32,
        "v3_ir": str(BEST / "ir/riftwild_den.ir.json"),
        "v3_cal": str(BEST / "ir/riftwild_den.cal.json"),
        "ref": str(BEST / "ir/riftwild_den.ref.json"),
        "take": str(SC / "originals/riftwild_secret_dungeon.wav"),
        "midi_dir": str(MIDI_ROOT / "riftwild-secret-dungeon"),
    },
]


def decode_mono_rms_per_row(mp3_path: Path, t0: float, row_sec: float, n_rows: int, sr: int = 16000) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(mp3_path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd)
    x = np.frombuffer(raw, dtype=np.float32)
    rms = np.zeros(n_rows, dtype=np.float64)
    for r in range(n_rows):
        s0 = max(0, int((t0 + r * row_sec) * sr))
        s1 = min(len(x), int((t0 + (r + 1) * row_sec) * sr))
        if s1 > s0:
            seg = x[s0:s1]
            rms[r] = float(np.sqrt(np.mean(seg * seg)))
    return rms


def read_midi_notes(mid_path: Path, shift_s: float = SUNO_MIDI_SHIFT, min_dur: float = 0.045) -> list[dict]:
    mf = mido.MidiFile(str(mid_path))
    tempo = 500000
    tpb = mf.ticks_per_beat
    events = []
    for tr in mf.tracks:
        t_ticks = 0
        for msg in tr:
            t_ticks += msg.time
            events.append((t_ticks, msg))
    events.sort(key=lambda x: x[0])

    cur_s = 0.0
    last_tick = 0
    active = {}
    notes = []
    for tick, msg in events:
        if tick > last_tick:
            cur_s += mido.tick2second(tick - last_tick, tpb, tempo)
            last_tick = tick
        if msg.type == "set_tempo":
            tempo = msg.tempo
        elif msg.type == "note_on" and msg.velocity > 0:
            key = (getattr(msg, "channel", 0), msg.note)
            if key in active:
                st, vel = active.pop(key)
                if cur_s - st >= min_dur:
                    notes.append({"t": st + shift_s, "end": cur_s + shift_s, "midi": msg.note, "vel": vel})
            active[key] = (cur_s, msg.velocity)
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            key = (getattr(msg, "channel", 0), msg.note)
            if key in active:
                st, vel = active.pop(key)
                if cur_s - st >= min_dur:
                    notes.append({"t": st + shift_s, "end": cur_s + shift_s, "midi": msg.note, "vel": vel})
    return notes


def read_drum_midi_hits(mid_path: Path, shift_s: float = SUNO_MIDI_SHIFT) -> list[dict]:
    mf = mido.MidiFile(str(mid_path))
    tempo = 500000
    tpb = mf.ticks_per_beat
    events = []
    for tr in mf.tracks:
        t_ticks = 0
        for msg in tr:
            t_ticks += msg.time
            events.append((t_ticks, msg))
    events.sort(key=lambda x: x[0])

    cur_s = 0.0
    last_tick = 0
    hits = []
    for tick, msg in events:
        if tick > last_tick:
            cur_s += mido.tick2second(tick - last_tick, tpb, tempo)
            last_tick = tick
        if msg.type == "set_tempo":
            tempo = msg.tempo
        elif msg.type == "note_on" and msg.velocity > 0:
            hits.append({"t": cur_s + shift_s, "note": msg.note, "vel": msg.velocity})
    return hits


def rms_to_db(v: float) -> float:
    return 20.0 * math.log10(max(v, 1e-7))


def smooth_bar_gains(gains: list[float], max_step: float = 0.12) -> list[float]:
    g = list(gains)
    n = len(g)
    if n <= 2:
        return g
    out = [g[0]]
    for i in range(1, n):
        target = g[i]
        if 0 < i < n - 2:
            target = 0.20 * g[i - 1] + 0.60 * g[i] + 0.20 * g[i + 1]
        prev = out[-1]
        diff = target - prev
        step_lim = max_step if i < n - 2 else 0.22
        if diff > step_lim:
            target = prev + step_lim
        elif diff < -step_lim:
            target = prev - step_lim
        out.append(round(max(0.15, min(1.0, target)), 4))
    return out


def snap_to_16th(t: float, t0: float, row_sec: float, n_rows: int, rpb: int) -> int | None:
    r = int(round((t - t0) / row_sec))
    if rpb == 32:
        r = int(round(r / 2.0)) * 2
    if 0 <= r < n_rows:
        return r
    return None


def extract_bar_chord(stems: dict, b: int, rpb: int, t0: float, row_sec: float) -> tuple[int, int, int, float, str] | None:
    """Return (root_pc, iv1, iv2, score, quality) if bar b has a clear >=3-note chord across harmony stems."""
    bar_t0 = t0 + b * rpb * row_sec
    bar_t1 = t0 + (b + 1) * rpb * row_sec
    pc_weights = np.zeros(12, dtype=np.float64)
    poly_slots = Counter()
    for sname, sdata in stems.items():
        w_stem = 1.2 if sname.lower() in {"keyboard", "strings", "guitar", "brass", "synth"} else 0.8
        for n in sdata["notes"]:
            ov0 = max(bar_t0, n["t"])
            ov1 = min(bar_t1, n["end"])
            if ov1 <= ov0:
                continue
            dur = ov1 - ov0
            pc = n["midi"] % 12
            pc_weights[pc] += dur * (n["vel"] / 127.0) * w_stem
            slot = int((ov0 - bar_t0) / (row_sec * 4))
            poly_slots[slot] += 1

    total_w = float(np.sum(pc_weights))
    if total_w < 0.25:
        return None
    active_pcs = int(np.sum(pc_weights > total_w * 0.08))
    if active_pcs < 3:
        return None

    best = None
    for root in range(12):
        for qname, (iv1, iv2), bonus in CHORD_TEMPLATES:
            p0, p1, p2 = root, (root + iv1) % 12, (root + iv2) % 12
            # Require all 3 tones to have real presence (except power chord which uses 2 pcs + oct)
            if qname == "pow":
                if pc_weights[p0] < total_w * 0.15 or pc_weights[p1] < total_w * 0.15:
                    continue
                cov = (pc_weights[p0] + pc_weights[p1]) / total_w
            else:
                if min(pc_weights[p0], pc_weights[p1], pc_weights[p2]) < total_w * 0.06:
                    continue
                cov = (pc_weights[p0] + pc_weights[p1] + pc_weights[p2]) / total_w
            sc = cov * bonus
            if best is None or sc > best[3]:
                best = (root, iv1, iv2, sc, qname)
    if best is None or best[3] < 0.62:
        return None
    return best


def velocity(note: dict, fallback: float) -> float:
    """IR stores MIDI bytes. Accept older, fractional velocity exports too."""
    value = note.get("velocity")
    if value is None:
        return fallback
    if not 0 <= value <= 127:
        raise ValueError(f"invalid MIDI velocity: {value}")
    return value / 127.0 if isinstance(value, int) or value > 1 else value


def arrange_track(cfg: dict, ir_out: Path) -> dict:
    slug = cfg["slug"]
    dir_slug = cfg["dir_slug"]
    v3_ir_path = Path(cfg["v3_ir"])
    v3_cal_path = Path(cfg["v3_cal"])
    ir = json.loads(v3_ir_path.read_text())

    grid = ir["grid"]
    n_rows = ir["rows"]
    dur = ir["duration"]
    bpm = grid["bpm"]
    t0 = grid["t0"]
    rpb = grid["rows_per_beat"] * grid["beats_per_bar"]
    row_sec = 60.0 / (bpm * grid["rows_per_beat"])
    n_bars = len(ir["bar_gain"]) if ir.get("bar_gain") else (n_rows + rpb - 1) // rpb
    used_lead_stems = ir.get("notes", {}).get("stems_lead", ["Synth", "Keyboard", "Brass"])

    mdir = Path(cfg["midi_dir"])
    stems = {}
    drum_mid_path = None
    for mp in sorted(mdir.rglob("*.mid")):
        if "[studio Get MIDI]" in mp.name:
            continue
        stem_name = mp.name.split("(")[-1].split(")")[0]
        if stem_name.lower() == "drums":
            drum_mid_path = mp
            continue
        if stem_name.lower() in EXCLUDE_STEMS:
            continue
        mp3_path = mp.with_suffix(".mp3")
        if not mp3_path.exists():
            continue
        notes = read_midi_notes(mp)
        if len(notes) < 8:
            continue
        rms = decode_mono_rms_per_row(mp3_path, t0, row_sec, n_rows)
        stems[stem_name] = {"notes": notes, "rms": rms, "mid": mp, "mp3": mp3_path}

    if not stems:
        raise ValueError(f"{slug}: no usable paired MIDI/audio stems in {mdir}")
    if drum_mid_path is None:
        print(f"{slug}: no drum MIDI, skipping drum enhancement", file=sys.stderr)
    if n_bars != (n_rows + rpb - 1) // rpb:
        raise ValueError(f"{slug}: gain table does not match score length")
    # Require a continuing note as well as energy. A loud neighbouring
    # chord cannot by itself justify extending the previous melody.
    sounding = np.zeros((n_rows, 12), dtype=bool)
    for sn in used_lead_stems:
        for mn in stems.get(sn, {}).get("notes", []):
            start = max(0, round((mn["t"] - t0) / row_sec))
            end = max(0, round((mn["end"] - t0) / row_sec))
            sounding[start:end, mn["midi"] % 12] = True

    lead_rms_sq = np.zeros(n_rows, dtype=np.float64)
    for sn in used_lead_stems:
        if sn in stems:
            lead_rms_sq += stems[sn]["rms"] ** 2
    if float(np.max(lead_rms_sq)) < 1e-10:
        for sdata in stems.values():
            lead_rms_sq += sdata["rms"] ** 2
    lead_rms = np.sqrt(lead_rms_sq)

    # =========================================================================
    # 1. AUDIO-GUIDED SUSTAIN RECOVERY + LEGATO PROTECTION + ENV DURATION (v4)
    # =========================================================================
    lead = [dict(n) for n in sorted(ir["lead"], key=lambda x: x["row"])]
    if rpb == 32:
        for n in lead:
            n["row"] = int(n["row"]) & ~1

    # Remove 1-row/2-row grace blips stealing CH2 mid-hold
    cleaned_lead = []
    grace_removed = 0
    i = 0
    while i < len(lead):
        cur = lead[i]
        if (i + 2 < len(lead)
            and not sounding[lead[i + 1]["row"], lead[i + 1]["midi"] % 12]
            and cur["length"] >= 4
            and lead[i + 1]["length"] <= 2
            and lead[i + 2]["midi"] == cur["midi"]
            and lead[i + 1]["row"] <= cur["row"] + cur["length"] + 2
            and lead[i + 2]["row"] <= lead[i + 1]["row"] + 4):
            cur["length"] = (lead[i + 2]["row"] + lead[i + 2]["length"]) - cur["row"]
            cur["artic"] = False
            cleaned_lead.append(cur)
            grace_removed += 1
            i += 3
            continue
        cleaned_lead.append(cur)
        i += 1
    lead = cleaned_lead

    # Audio-guided sustain recovery
    extended_notes = 0
    total_rows_recovered = 0
    artic_cleared = 0
    for idx, n in enumerate(lead):
        r0 = n["row"]
        r_end = r0 + n["length"]
        next_r = lead[idx + 1]["row"] if idx + 1 < len(lead) else n_rows
        if r_end >= next_r:
            n["length"] = max(1, next_r - r0)
        onset_rms = float(np.max(lead_rms[r0:min(n_rows, r0 + 3)])) if r0 < n_rows else 0.0
        if onset_rms > 1e-4:
            thresh = onset_rms * 0.20  # -14 dB relative to onset
            ext = r_end
            while (ext < min(next_r, n_rows) and lead_rms[ext] >= thresh
                   and sounding[ext, n["midi"] % 12]):
                ext += 1
            if rpb == 32 and ext < next_r:
                ext = min(next_r, ext & ~1)
            if ext > r_end:
                total_rows_recovered += (ext - r_end)
                extended_notes += 1
                n["length"] = ext - r0
        if n["length"] >= 6 and n.get("artic", False):
            n["artic"] = False
            artic_cleared += 1

    # =========================================================================
    # 2. BAR GAIN SMOOTHING (v4)
    # =========================================================================
    old_gains = list(ir.get("bar_gain", [1.0] * n_bars))
    new_gains = smooth_bar_gains(old_gains, max_step=0.12)
    old_styles = list(ir.get("bar_style", [0x89] * n_bars))
    new_styles = list(old_styles)

    # =========================================================================
    # 3. MULTI-STEM CH1 ACCOMPANIMENT + FLAVOR SELECTION (v4)
    # =========================================================================
    v3_counter = [dict(n) for n in sorted(ir["counter"], key=lambda x: x["row"])]
    lead_by_bar: dict[int, list[dict]] = {}
    for n in lead:
        lead_by_bar.setdefault(n["row"] // rpb, []).append(n)
    v3_c_by_bar: dict[int, list[dict]] = {}
    for n in v3_counter:
        v3_c_by_bar.setdefault(n["row"] // rpb, []).append(n)

    counter_by_bar: dict[int, list[dict]] = {}
    bar_flavor_winner: dict[str, str] = {}
    flavor_bars_upgraded = 0
    secondary_stem_bars = 0

    for b in range(n_bars):
        r0 = b * rpb
        r1 = min(n_rows, (b + 1) * rpb)
        bar_lead = lead_by_bar.get(b, [])
        lead_med = float(np.median([n["midi"] for n in bar_lead])) if bar_lead else 67.0
        cur_c = v3_c_by_bar.get(b, [])

        # Score candidate non-lead flavor stems in this bar
        best_stem = None
        best_score = 0.0
        best_notes = None
        for sname, sdata in stems.items():
            bonus = FLAVOR_BONUS.get(sname.lower(), 1.0)
            bar_rms = float(np.mean(sdata["rms"][r0:r1]))
            if bar_rms < 0.015:
                continue
            bar_t0 = t0 + r0 * row_sec
            bar_t1 = t0 + r1 * row_sec
            sn_notes = [n for n in sdata["notes"] if n["end"] > bar_t0 and n["t"] < bar_t1]
            if not sn_notes:
                continue
            is_secondary = sname not in used_lead_stems
            sc = bar_rms * bonus * (1.25 if is_secondary else 0.75)
            if sc > best_score:
                best_score = sc
                best_stem = sname
                best_notes = sn_notes

        # Upgrade silent/thin CH1 bars with best flavor stem
        if not cur_c and best_notes:
            # Extract monophonic line snapped to 16th grid, register-separated below lead
            by_row = {}
            for mn in best_notes:
                rr = snap_to_16th(mn["t"], t0, row_sec, n_rows, rpb)
                if rr is None or not (r0 <= rr < r1):
                    continue
                length = max(2 if rpb == 32 else 1, int(round((mn["end"] - mn["t"]) / row_sec)))
                if rpb == 32:
                    length = max(2, (length + 1) & ~1)
                midi = int(mn["midi"])
                while midi > lead_med - 4 and midi >= 48:
                    midi -= 12
                while midi < 45:
                    midi += 12
                cand = {"row": rr, "length": min(length, r1 - rr), "midi": midi, "velocity": mn["vel"], "artic": length <= 2}
                if rr not in by_row or cand["velocity"] > by_row[rr]["velocity"]:
                    by_row[rr] = cand
            cand_list = sorted(by_row.values(), key=lambda x: x["row"])
            for k in range(len(cand_list) - 1):
                cand_list[k]["length"] = min(cand_list[k]["length"], max(1, cand_list[k + 1]["row"] - cand_list[k]["row"]))
            if cand_list:
                counter_by_bar[b] = cand_list
                bar_flavor_winner[str(b)] = best_stem
                flavor_bars_upgraded += 1
                if best_stem not in used_lead_stems:
                    secondary_stem_bars += 1
                continue

        counter_by_bar[b] = cur_c

    # =========================================================================
    # 4. v5 UPGRADE 2: REAL HARDWARE 30Hz 3-NOTE CHORD ARPEGGIOS ON CH1
    # =========================================================================
    bar_arp = [0] * n_bars
    arp_bars_info = []
    for b in range(n_bars):
        cnotes = counter_by_bar.get(b, [])
        if not cnotes:
            continue
        # Only engage 30Hz hardware chord arpeggio on chordal/accompaniment bars (not rapid 16th counter-melodies)
        avg_len = float(np.mean([n["length"] for n in cnotes]))
        is_chordal_role = (len(cnotes) <= 5 and avg_len >= 4.0
                           and len({n["midi"] % 12 for n in cnotes}) == 1
                           and all(not n.get("artic") for n in cnotes))
        if not is_chordal_role:
            continue
        ch = extract_bar_chord(stems, b, rpb, t0, row_sec)
        if ch is None:
            continue
        root_pc, iv1, iv2, sc, qname = ch
        if not (1 <= iv1 <= 15 and 1 <= iv2 <= 15):
            continue
        # Never rewrite a moving line or transpose a scored note to fit a chord.
        # Rotate the triad so the existing voice is the first sounding pitch.
        base = cnotes[0]["midi"] % 12
        offsets = sorted({(root_pc + i - base) % 12 for i in (0, iv1, iv2)})
        if len(offsets) != 3 or offsets[0] != 0:
            continue
        _, iv1, iv2 = offsets
        bar_arp[b] = (iv2 << 4) | iv1
        # Ensure CH1 duty in arp bars is thin/crisp (12.5% = 0x00 or 25% = 0x10 in bits 5..4 of bar_style)
        if b < len(new_styles):
            new_styles[b] = (new_styles[b] & ~0x30) | (0x00 if (b % 2 == 0) else 0x10)
        arp_bars_info.append({"bar": b, "time_s": round(b * rpb * row_sec, 2), "chord": qname, "iv1": iv1, "iv2": iv2, "score": round(sc, 2)})

    # Flatten counter and enforce non-overlapping 16th-aligned rows
    clean_counter = []
    for b in range(n_bars):
        for cn in counter_by_bar.get(b, []):
            if rpb == 32:
                cn["row"] = int(cn["row"]) & ~1
            clean_counter.append(cn)
    clean_counter.sort(key=lambda x: x["row"])
    dedup_c = []
    for cn in clean_counter:
        if dedup_c and cn["row"] == dedup_c[-1]["row"]:
            continue
        if dedup_c:
            dedup_c[-1]["length"] = min(dedup_c[-1]["length"], max(1, cn["row"] - dedup_c[-1]["row"]))
        dedup_c.append(cn)
    clean_counter = dedup_c

    # =========================================================================
    # 5. v4/v5 PER-ROW VELOCITY & SUSTAIN (row_expr) + v5 CH2 MICRO-PHRASING (row_fx)
    # =========================================================================
    row_expr = [0xEE] * n_rows
    row_fx = [0] * n_rows

    # Build lead MIDI velocity lookup from Suno lead stems
    lead_mid_vels: dict[tuple[int, int], float] = {}
    for sn in used_lead_stems:
        if sn not in stems:
            continue
        for mn in stems[sn]["notes"]:
            rr = snap_to_16th(mn["t"], t0, row_sec, n_rows, rpb)
            if rr is not None:
                v = mn["vel"] / 127.0
                key = (rr, mn["midi"])
                lead_mid_vels[key] = max(v, lead_mid_vels.get(key, 0.0))

    # Normalize lead RMS for velocity mapping
    nz_lrms = lead_rms[lead_rms > 1e-4]
    p15_l = float(np.percentile(nz_lrms, 15)) if len(nz_lrms) else 0.02
    p90_l = float(np.percentile(nz_lrms, 90)) if len(nz_lrms) else 0.25

    ch2_vel_levels = []
    ch2_sustain_count = 0
    ch2_duty_flicks = 0
    ch2_scoops = 0
    ch2_scoop_rows = []
    ch2_flick_rows = []

    for idx, n in enumerate(lead):
        r = n["row"]
        if not (0 <= r < n_rows):
            continue
        dur_s = n["length"] * row_sec
        # Disabling decay on an unconfirmed long note can obscure the
        # next melody even if the tracker kept the same pitch in its IR.
        tail = sounding[r + n["length"] // 2:r + n["length"], n["midi"] % 12]
        long_hold = dur_s >= 0.72 and len(tail) > 0 and tail.mean() >= .8
        if long_hold:
            ch2_sustain_count += 1
        # Combine MIDI velocity + local stem RMS
        mv = lead_mid_vels.get((r, n["midi"]), velocity(n, 0.75))
        rv = float(lead_rms[r])
        rv_norm = np.clip((rv - p15_l) / max(p90_l - p15_l, 1e-4), 0.0, 1.0)
        comb = 0.55 * mv + 0.45 * rv_norm
        # Map to 0..7 (vol 8..15); keep strong holds high so CH2 stays upfront
        v_idx = int(np.clip(round(comb * 7.0), 1 if not long_hold else 4, 7))
        if idx and r - lead[idx - 1]["row"] <= 4 and ch2_vel_levels:
            last = ch2_vel_levels[-1]
            v_idx = max(last - 2, min(last + 2, v_idx))
        ch2_vel_levels.append(v_idx)
        row_expr[r] = (v_idx << 5) | (0x10 if long_hold else 0x00) | (row_expr[r] & 0x0F)

        # v5 CH2 Micro-Phrasing (row_fx: bit0 = duty flick, bit1 = pitch scoop)
        prev_n = lead[idx - 1] if idx > 0 else None
        gap = (r - (prev_n["row"] + prev_n["length"])) if prev_n is not None else 99
        leap = (n["midi"] - prev_n["midi"]) if prev_n is not None else 0
        bar_idx = r // rpb
        bar_duty = new_styles[bar_idx] & 0xC0 if bar_idx < len(new_styles) else 0x80

        fx_bits = 0
        # Bit 0: 2-frame 12.5% duty attack transient flick on accented/phrase-opening notes
        if dur_s >= .17 and not n.get("artic") and bar_duty != 0x00 and (comb >= 0.70 or gap >= 2 or leap >= 5 or (r % rpb == 0 and v_idx >= 5)):
            fx_bits |= 0x01
            ch2_duty_flicks += 1
            ch2_flick_rows.append(r)

        # Bit 1: 2-frame expressive pitch scoop (-2st -> -1st -> target) on held phrase entries / upward leaps
        if (dur_s >= .32 and n["midi"] >= 50 and not n.get("artic", False)
                and (gap >= 2 or leap >= 3 or (r % rpb == 0 and n["length"] >= 6))):
            fx_bits |= 0x02
            ch2_scoops += 1
            ch2_scoop_rows.append(r)

        row_fx[r] = fx_bits

    ch1_vel_levels = []
    sustained_ch1_notes = 0
    for cn in clean_counter:
        r = cn["row"]
        if not (0 <= r < n_rows):
            continue
        b = r // rpb
        is_arp_bar = bar_arp[b] != 0
        v = velocity(cn, 0.55)
        # Keep CH1 arp bars controlled (vol idx 0..3 -> vol 5..8) so CH2-CH1 >= +4 dB
        if is_arp_bar:
            c_idx = int(np.clip(round(v * 4.5), 0, 3))
            c_sust = 1 if cn["length"] * row_sec >= .17 else 0
        else:
            c_idx = int(np.clip(round(v * 6.0), 0, 5))
            c_sust = 1 if (cn["length"] * row_sec >= 0.65 and not cn.get("artic", False)) else 0
        if c_sust:
            sustained_ch1_notes += 1
        ch1_vel_levels.append(c_idx)
        row_expr[r] = (row_expr[r] & 0xF0) | ((c_idx & 0x07) << 1) | c_sust

    # =========================================================================
    # 6. v5 UPGRADE 3: EXPRESSIVE CH4 DRUM GROOVE & FILLS (from Suno Drums MIDI)
    # =========================================================================
    drums_by_row: dict[int, list[dict]] = {}
    for h in ir.get("drums", []):
        rr = int(h["row"])
        if rpb == 32:
            rr = rr & ~1
        if 0 <= rr < n_rows:
            drums_by_row.setdefault(rr, []).append(dict(h, row=rr))

    ghost_snares_added = 0
    tom_hits_added = 0
    crashes_added = 0
    fill_bars = []
    crash_rows = []
    ghost_rows = []

    if drum_mid_path is not None:
        dhits = read_drum_midi_hits(drum_mid_path)
        snare_vels = [h["vel"] for h in dhits if h["note"] in {38, 40}]
        snare_p90 = float(np.percentile(snare_vels, 90)) if snare_vels else 100.0

        # Group MIDI hits by 16th-snapped row
        midi_by_row: dict[int, list[dict]] = {}
        for h in dhits:
            rr = snap_to_16th(h["t"], t0, row_sec, n_rows, rpb)
            if rr is not None:
                midi_by_row.setdefault(rr, []).append(h)

        # (a) Ghost snares: MIDI snares/rims on weak 16th subdivisions (rib % 4 == 2) without kick/main snare
        for rr, hs in midi_by_row.items():
            rib = rr % rpb
            is_weak_16th = (rib % 4 == 2) if rpb == 32 else (rib % 2 == 1)
            if not is_weak_16th:
                continue  # keep main quarter/eighth beats punchy
            existing = {x["cls"] for x in drums_by_row.get(rr, [])}
            if existing & {"kick", "snare", "clap", "tom_hi", "tom_mid", "tom_lo", "crash"}:
                continue
            soft_snares = [h for h in hs if h["note"] in {37, 38, 39, 40} and (h["vel"] <= snare_p90 * 0.92 or rib in {6, 14, 22, 30})]
            if soft_snares:
                drums_by_row.setdefault(rr, []).append({"row": rr, "cls": "snare_ghost", "strength": 0.45})
                ghost_snares_added += 1
                ghost_rows.append(rr)

        # Convert off-beat 16th-subdivision snares (syncopated ghost notes, not primary backbeats) into crisp snare_ghost
        snare_rib_counts = Counter(
            rr % rpb for rr, hs in drums_by_row.items() for x in hs if x["cls"] == "snare"
        )
        top_backbeats = {rib for rib, _ in snare_rib_counts.most_common(2)}
        for rr, hs in list(drums_by_row.items()):
            rib = rr % rpb
            is_weak_16th = (rib % 4 == 2) if rpb == 32 else (rib % 2 == 1)
            if not is_weak_16th or rib in top_backbeats:
                continue
            for x in hs:
                if x["cls"] == "snare":
                    x["cls"] = "snare_ghost"
                    x["strength"] = 0.45
                    ghost_snares_added += 1
                    ghost_rows.append(rr)

        # (b) Pitched-noise tom fills at 4-bar/8-bar boundaries (last beat of bar: rows rpb-8 .. rpb-2)
        for b in range(n_bars):
            if b % 4 != 3:
                continue
            w0 = b * rpb + (rpb - 8)
            w1 = min(n_rows, (b + 1) * rpb)
            # Check for GM toms (41..50) or Suno percussion/fill density in last beat
            tom_cand_rows = []
            for rr in range(w0, w1, 2 if rpb == 32 else 1):
                hs = midi_by_row.get(rr, [])
                has_tom_or_perc = any(h["note"] in {41, 43, 45, 47, 48, 50} or (59 <= h["note"] <= 78) for h in hs)
                has_snare_fill = any(h["note"] in {38, 40} for h in hs)
                if has_tom_or_perc or has_snare_fill:
                    tom_cand_rows.append(rr)
            if len(tom_cand_rows) >= 2:
                # Map descending pitched-noise toms across up to 3 fill hits: tom_hi -> tom_mid -> tom_lo
                sel = tom_cand_rows[-3:] if len(tom_cand_rows) >= 3 else tom_cand_rows
                tom_seq = ["tom_hi", "tom_mid", "tom_lo"][3 - len(sel):]
                for rr, tcls in zip(sel, tom_seq):
                    # Replace non-kick hits on fill rows with pitched tom
                    cur = [x for x in drums_by_row.get(rr, []) if x["cls"] not in {"closed_hat", "open_hat", "hat_ghost", "snare_ghost", "snare"}]
                    if not any(x["cls"] == "kick" for x in cur):
                        cur.append({"row": rr, "cls": tcls, "strength": 0.85})
                        drums_by_row[rr] = cur
                        tom_hits_added += 1
                fill_bars.append({"bar": b, "time_s": round(w0 * row_sec, 2), "hits": len(sel)})

        # (c) Section-downbeat cymbal crashes (bar 0 or 8-bar entries / energy lifts with MIDI crash/cymbal)
        for b in range(n_bars):
            rr = b * rpb
            if rr >= n_rows:
                continue
            hs = midi_by_row.get(rr, []) + midi_by_row.get(rr + 2, [])
            has_cymbal = any(h["note"] in {49, 51, 52, 55, 57, 46} for h in hs)
            gain_lift = (b > 0 and new_gains[b] - new_gains[b - 1] >= 0.08)
            is_section_entry = (b == 0) or (b % 8 == 0 and (has_cymbal or new_gains[b] >= 0.70)) or (b % 4 == 0 and has_cymbal and gain_lift)
            if is_section_entry:
                # On a true section-downbeat crash, let DR_CRASH ring on CH4 (CH3 bass supplies the downbeat low-end)
                cur = [x for x in drums_by_row.get(rr, []) if x["cls"] != "kick"]
                if not any(x["cls"] == "crash" for x in cur):
                    cur.append({"row": rr, "cls": "crash", "strength": 0.95})
                    drums_by_row[rr] = cur
                    crashes_added += 1
                    crash_rows.append(rr)

    # Flatten drums and verify 0 odd-32nd rows
    final_drums = []
    for rr in sorted(drums_by_row.keys()):
        if rpb == 32:
            assert rr % 2 == 0, f"odd 32nd drum row {rr}"
        for h in drums_by_row[rr]:
            final_drums.append(h)

    # Save v5 IR + copy cal.json alongside
    ir_v5 = dict(ir)
    ir_v5["lead"] = lead
    ir_v5["counter"] = clean_counter
    ir_v5["drums"] = final_drums
    ir_v5["bar_gain"] = new_gains
    ir_v5["bar_style"] = new_styles
    ir_v5["row_expr"] = row_expr
    ir_v5["bar_arp"] = bar_arp
    ir_v5["row_fx"] = row_fx
    ir_v5["notes"] = dict(ir.get("notes", {}))
    ir_v5["notes"]["arranger"] = "v5 expressive (v4 sustain/vel/flavor + CH2 duty-flick/scoop + CH1 30Hz chord arps + CH4 ghost/tom/crash)"
    ir_v5["notes"]["v5_arp_bars"] = arp_bars_info[:24]

    ir_out.mkdir(parents=True, exist_ok=True)
    out_ir = ir_out / f"{slug}.ir.json"
    out_cal = ir_out / f"{slug}.cal.json"
    out_ir.write_text(json.dumps(ir_v5))
    if v3_cal_path.exists():
        shutil.copy2(v3_cal_path, out_cal)

    ch1_bars_after = len(set(n["row"] // rpb for n in clean_counter))
    ch1_bars_before = len(set(n["row"] // rpb for n in v3_counter))
    max_gj_before = max((abs(old_gains[b] - old_gains[b - 1]) for b in range(1, n_bars)), default=0.0)
    max_gj_after = max((abs(new_gains[b] - new_gains[b - 1]) for b in range(1, n_bars)), default=0.0)

    stats = {
        "slug": slug,
        "dir_slug": dir_slug,
        "title": cfg["title"],
        "track": cfg["track"],
        "slot": cfg["slot"],
        "render": cfg.get("render"),
        "rows": n_rows,
        "bars": n_bars,
        "rpb": rpb,
        "row_sec": round(row_sec, 6),
        "duration_s": round(dur, 2),
        "grace_blips_removed": grace_removed,
        "lead_notes_extended": extended_notes,
        "lead_rows_recovered": total_rows_recovered,
        "ch2_long_sustain_notes": ch2_sustain_count,
        "ch2_duty_flicks": ch2_duty_flicks,
        "ch2_pitch_scoops": ch2_scoops,
        "ch1_arp_bars": len(arp_bars_info),
        "ch1_active_bars_v3": ch1_bars_before,
        "ch1_active_bars_v5": ch1_bars_after,
        "ch1_flavor_bars_upgraded": flavor_bars_upgraded,
        "ch4_ghost_snares": ghost_snares_added,
        "ch4_tom_fill_hits": tom_hits_added,
        "ch4_tom_fill_bars": len(fill_bars),
        "ch4_crashes": crashes_added,
        "max_bar_gain_jump_v3": round(max_gj_before, 3),
        "max_bar_gain_jump_v5": round(max_gj_after, 3),
        "highlights": {
            "arp_bars": arp_bars_info[:6],
            "scoop_times_s": [round(r * row_sec, 2) for r in ch2_scoop_rows[:12]],
            "fill_bars": fill_bars[:6],
            "crash_times_s": [round(r * row_sec, 2) for r in crash_rows[:8]],
            "ghost_times_s": [round(r * row_sec, 2) for r in ghost_rows[:8]],
        },
    }
    print(
        f"[{dir_slug:24s}] ext={extended_notes:2d}(+{total_rows_recovered:3d}r) sust={ch2_sustain_count:2d} "
        f"flick={ch2_duty_flicks:3d} scoop={ch2_scoops:3d} arpBars={len(arp_bars_info):2d}/{n_bars:2d} "
        f"CH4(ghost={ghost_snares_added:2d} tom={tom_hits_added:2d} crash={crashes_added:2d})"
    )
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="Expressive v5 Suno-to-GBC Arranger")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--tracks", nargs="+", help="Track slugs or directory names")
    group.add_argument("--all", action="store_true", help="All configured tracks")
    ap.add_argument("--config", type=Path, help="JSON array with the ALL_TRACKS schema")
    ap.add_argument("--out-dir", type=Path, default=V5 / "ir", help="Output IR directory")
    ap.add_argument("--manifest-out", type=Path, default=V5 / "manifest-v5.json")
    ap.add_argument("--stats-out", type=Path, default=V5 / "v5_arrange_stats.json")
    args = ap.parse_args()

    catalog = json.loads(args.config.read_text()) if args.config else ALL_TRACKS
    if not isinstance(catalog, list) or not catalog:
        ap.error("expected a nonempty track list")
    aliases = {}
    tracks = set()
    for c in catalog:
        for key in ALL_TRACKS[0]:
            if key not in c:
                ap.error(f"missing field {key} in {c.get('slug', '?')}")
        if not re.fullmatch("[a-z][a-z0-9_]*", c["slug"]) or c["track"] in tracks:
            ap.error(f"invalid slug or duplicate track: {c['slug']}")
        tracks.add(c["track"])
        for key in {c["slug"], c["dir_slug"]}:
            if key in aliases:
                ap.error(f"ambiguous track alias: {key}")
            aliases[key] = c
    wanted = set(args.tracks or [])
    unknown = wanted - aliases.keys()
    if unknown:
        ap.error(f"unknown tracks: {sorted(unknown)}")
    selected = [c for c in catalog if args.all or wanted.intersection({c["slug"], c["dir_slug"]})]
    for c in selected:
        for key in ("v3_ir", "v3_cal", "ref", "take", "midi_dir"):
            if not Path(c[key]).exists():
                ap.error(f"{c['slug']}: missing {key}: {c[key]}")

    all_stats = []
    manifest = []
    for cfg in selected:
        st = arrange_track(cfg, args.out_dir)
        all_stats.append(st)
        entry = {
            "track": cfg["track"],
            "slug": cfg["slug"],
            "ir": str(args.out_dir / f"{cfg['slug']}.ir.json"),
            "ref": cfg["ref"],
            "take": cfg["take"],
            "lead_duty": 128,
            "lead_envelope": 240,
            "counter_duty": 0,
            "counter_envelope": 144,
            "wave_level": cfg["wave_level"],
            "wave_shape": 1,
            "cal": str(args.out_dir / f"{cfg['slug']}.cal.json"),
        }
        if cfg.get("render"):
            entry["render"] = cfg["render"]
        manifest.append(entry)

    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    args.manifest_out.write_text(json.dumps(manifest, indent=2))
    args.stats_out.parent.mkdir(parents=True, exist_ok=True)
    args.stats_out.write_text(json.dumps(all_stats, indent=2))
    print(f"Wrote {args.manifest_out} ({len(manifest)} tracks) and {args.stats_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
