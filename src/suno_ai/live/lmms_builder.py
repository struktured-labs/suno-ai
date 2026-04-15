"""Build LMMS .mmp projects from (MIDI clip + sample bank) inputs.

Given a mido.MidiFile (or .mid file path) and a Bank, generate an LMMS project
where the captured MIDI plays through an AudioFileProcessor instrument built
from the bank.

Strategies per bank kind:
- **drums**: one AFP track per GM note (kick/snare/hat/crash/etc). Picks the
  top-confidence sample per class. Keyrange clamped to its GM note.
- **bass / melody**: one AFP track per sample, keyrange clamped to the zone
  around the sample's root note so each zone plays its sample with minimal
  pitch-shifting.
- **fx**: single AFP track with one chosen FX sample, full keyboard range,
  pitch-shift everything.

The LMMS project XML is written directly — no lmms-mcp dependency because we
need multi-track AFP which the existing writer doesn't support.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import mido

from .sample_bank import Bank, Sample


@dataclass
class TrackPlan:
    """A plan for one LMMS instrument track."""

    name: str
    sample_path: str         # absolute path
    basenote: int            # MIDI note that plays the sample at original pitch
    firstkey: int            # lowest MIDI note this track responds to
    lastkey: int             # highest MIDI note this track responds to
    volume: int = 100


# ---------------------------------------------------------------------------
# Keyrange planning per bank kind
# ---------------------------------------------------------------------------


def plan_tracks(bank: Bank) -> list[TrackPlan]:
    """Given a Bank, decide how samples map to instrument tracks."""
    if bank.kind == "drums":
        return _plan_drums(bank)
    elif bank.kind == "bass":
        return _plan_pitched(bank, kind_label="bass")
    elif bank.kind == "melody":
        return _plan_pitched(bank, kind_label="melody")
    elif bank.kind == "fx":
        return _plan_fx(bank)
    else:
        raise ValueError(f"Unknown bank kind: {bank.kind}")


def _plan_drums(bank: Bank) -> list[TrackPlan]:
    """For drums, pick the best sample per GM note and clamp keyrange to that note."""
    # Group samples by their GM note (stored in root_midi)
    by_note: dict[int, list[Sample]] = {}
    for s in bank.samples:
        by_note.setdefault(s.root_midi, []).append(s)

    # Pick the highest-confidence (then loudest) sample per GM note
    tracks: list[TrackPlan] = []
    for note, samples in sorted(by_note.items()):
        samples.sort(key=lambda s: (s.confidence, s.rms_db), reverse=True)
        best = samples[0]
        tracks.append(
            TrackPlan(
                name=f"drum {best.classification}",
                sample_path=str(Path(bank.bank_dir) / best.path),
                basenote=note,
                firstkey=note,
                lastkey=note,
            )
        )
    return tracks


def _plan_pitched(bank: Bank, kind_label: str) -> list[TrackPlan]:
    """For pitched banks, sort by root, split keyboard into zones, one track per zone.

    Each sample owns the range halfway to its neighbors. This gives minimal
    pitch-shifting (max half the gap) while covering the full keyboard.
    """
    # Sort by root MIDI, deduplicate by root (pick highest confidence per root)
    by_root: dict[int, Sample] = {}
    for s in bank.samples:
        existing = by_root.get(s.root_midi)
        if existing is None or s.confidence > existing.confidence or (
            s.confidence == existing.confidence and s.rms_db > existing.rms_db
        ):
            by_root[s.root_midi] = s

    roots = sorted(by_root.keys())
    if not roots:
        return []

    tracks: list[TrackPlan] = []
    for i, root in enumerate(roots):
        sample = by_root[root]
        # Compute zone: halfway to prev and next neighbor
        if i == 0:
            firstkey = max(0, root - 24)  # extend down 2 octaves if no neighbor below
        else:
            prev_root = roots[i - 1]
            firstkey = (prev_root + root) // 2 + 1  # halfway + 1 (next sample owns up to midpoint)

        if i == len(roots) - 1:
            lastkey = min(127, root + 24)  # extend up 2 octaves if no neighbor above
        else:
            next_root = roots[i + 1]
            lastkey = (root + next_root) // 2  # halfway (this sample owns through midpoint)

        tracks.append(
            TrackPlan(
                name=f"{kind_label} {sample.root_note}",
                sample_path=str(Path(bank.bank_dir) / sample.path),
                basenote=root,
                firstkey=firstkey,
                lastkey=lastkey,
            )
        )
    return tracks


def _plan_fx(bank: Bank) -> list[TrackPlan]:
    """FX: one AFP track with the first (highest RMS) sample, full keyrange."""
    if not bank.samples:
        return []
    samples = sorted(bank.samples, key=lambda s: s.rms_db, reverse=True)
    best = samples[0]
    return [
        TrackPlan(
            name=f"fx {best.classification or 'fx'}",
            sample_path=str(Path(bank.bank_dir) / best.path),
            basenote=60,
            firstkey=0,
            lastkey=127,
        )
    ]


# ---------------------------------------------------------------------------
# MIDI → LMMS tick conversion
# ---------------------------------------------------------------------------


def _midi_to_lmms_notes(
    midi_path: str | Path, bpm: float, lmms_tpqn: int = 48
) -> list[dict]:
    """Convert a .mid file into a list of LMMS-format note dicts.

    LMMS internal timing: 48 ticks per quarter note (confusingly different from
    the 192 ticks per BAR we use in some lmms-ai code — 48 TPQN * 4 beats = 192).

    Returns list of dicts: {key, pos, len, vel, pan}
    """
    mid = mido.MidiFile(str(midi_path))
    source_tpqn = mid.ticks_per_beat
    scale = lmms_tpqn / source_tpqn

    notes: list[dict] = []
    active: dict[int, tuple[int, int]] = {}  # note_number → (start_lmms_tick, velocity)
    abs_tick = 0

    for msg in mid.tracks[0]:
        abs_tick += msg.time
        lmms_tick = int(abs_tick * scale)

        if msg.type == "note_on" and msg.velocity > 0:
            active[msg.note] = (lmms_tick, msg.velocity)
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            if msg.note in active:
                start, vel = active.pop(msg.note)
                length = max(1, lmms_tick - start)
                notes.append(
                    {"key": msg.note, "pos": start, "len": length, "vel": vel, "pan": 0}
                )

    # Close any hanging notes
    for note_num, (start, vel) in active.items():
        notes.append({"key": note_num, "pos": start, "len": 48, "vel": vel, "pan": 0})

    return notes


# ---------------------------------------------------------------------------
# LMMS XML construction
# ---------------------------------------------------------------------------


def _indent(elem: ET.Element, level: int = 0) -> None:
    """In-place pretty-print for ElementTree (matches LMMS formatting)."""
    pad = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = pad + "  "
        for child in elem:
            _indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = pad
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = pad


def _build_afp_track(plan: TrackPlan, notes: list[dict], clip_len: int, midi_input: bool = False) -> ET.Element:
    """Build one AudioFileProcessor instrument track XML element."""
    track = ET.Element("track", {
        "name": plan.name,
        "muted": "0",
        "solo": "0",
        "type": "0",   # Instrument track
        "mutedBeforeSolo": "0",
    })
    inst_track = ET.SubElement(track, "instrumenttrack", {
        "vol": str(plan.volume),
        "pan": "0",
        "pitch": "0",
        "pitchrange": "1",
        "fxch": "0",
        "basenote": str(plan.basenote),
        "usemasterpitch": "0",
        "firstkey": str(plan.firstkey),
        "lastkey": str(plan.lastkey),
    })
    inst = ET.SubElement(inst_track, "instrument", {"name": "audiofileprocessor"})
    ET.SubElement(inst, "audiofileprocessor", {
        "src": plan.sample_path,
        "amp": "100",
        "sframe": "0",
        "eframe": "0",
        "lframe": "0",
        "looped": "1" if midi_input else "0",
        "reversed": "0",
        "interp": "1",
        "stutter": "1" if midi_input else "0",
    })
    ET.SubElement(inst_track, "eldata", {
        "ftype": "0", "fcut": "14000", "fres": "0.5", "fwet": "0",
    })
    ET.SubElement(inst_track, "fxchain", {"enabled": "0", "numofeffects": "0"})
    ET.SubElement(inst_track, "chordcreator", {
        "chord": "0", "chordrange": "1", "chord-enabled": "0",
    })
    ET.SubElement(inst_track, "arpeggiator", {
        "arptime": "100", "arprange": "1",
        "arp-enabled": "0", "arp": "0", "arpdir": "0", "arpgate": "100",
    })
    ET.SubElement(inst_track, "midiport", {
        "readable": "1" if midi_input else "0",
        "writable": "0", "inputchannel": "0", "outputchannel": "1",
        "basevelocity": "127",
        "fixedinputvelocity": "-1", "fixedoutputvelocity": "-1", "fixedoutputnote": "-1",
    })

    # Filter notes to this track's keyrange
    track_notes = [n for n in notes if plan.firstkey <= n["key"] <= plan.lastkey]
    if not track_notes:
        # Still need a midiclip placeholder so the track exists
        track_notes = []

    midiclip = ET.SubElement(track, "midiclip", {
        "pos": "0",
        "len": str(clip_len),
        "muted": "0",
        "off": "0",
        "type": "1",
        "name": plan.name,
        "steps": "16",
        "autoresize": "0",
    })
    for n in track_notes:
        ET.SubElement(midiclip, "note", {
            "key": str(n["key"]),
            "pos": str(n["pos"]),
            "len": str(n["len"]),
            "vol": str(n["vel"]),
            "pan": str(n["pan"]),
            "type": "0",
        })
    return track


def build_project(
    banks: list[Bank],
    midi_path: str | Path,
    output_mmp: str | Path,
    bpm: float = 135.0,
) -> Path:
    """Build an LMMS .mmp project that plays `midi_path` through the given banks.

    If multiple banks are provided, they're stacked as parallel instrument tracks
    all fed by the same MIDI clip. For drums/bass/melody layering, pass all three.
    """
    output_mmp = Path(output_mmp)
    output_mmp.parent.mkdir(parents=True, exist_ok=True)

    # Convert MIDI to LMMS-tick notes
    notes = _midi_to_lmms_notes(midi_path, bpm=bpm, lmms_tpqn=48)
    if notes:
        clip_len = max(n["pos"] + n["len"] for n in notes)
        # Round up to next bar (192 ticks = 1 bar)
        clip_len = ((clip_len + 191) // 192) * 192
    else:
        clip_len = 192  # 1 bar minimum

    # Root XML
    root = ET.Element("lmms-project", {
        "version": "31",
        "creator": "suno-ai live session",
        "creatorversion": "1.3.0-alpha.1",
        "type": "song",
    })
    ET.SubElement(root, "head", {
        "bpm": str(int(bpm)),
        "timesig_numerator": "4",
        "timesig_denominator": "4",
        "mastervol": "100",
        "masterpitch": "0",
    })
    song = ET.SubElement(root, "song")
    tc = ET.SubElement(song, "trackcontainer", {
        "type": "song", "width": "600", "x": "0", "y": "0",
        "maximized": "1", "visible": "1",
    })

    # Build one AFP track per planned keyrange, per bank
    track_count = 0
    for bank in banks:
        track_plans = plan_tracks(bank)
        for plan in track_plans:
            tc.append(_build_afp_track(plan, notes, clip_len))
            track_count += 1

    # Write XML
    _indent(root)
    tree = ET.ElementTree(root)
    tree.write(str(output_mmp), encoding="UTF-8", xml_declaration=True)

    return output_mmp


def build_jam_project(
    banks: list[Bank],
    output_mmp: str | Path,
    bpm: float = 135.0,
) -> Path:
    """Build an LMMS project for live jamming — MIDI input enabled, no pre-recorded notes.

    Open this in LMMS, connect your MIDI controller, and play the sample banks live.
    """
    output_mmp = Path(output_mmp)
    output_mmp.parent.mkdir(parents=True, exist_ok=True)

    root = ET.Element("lmms-project", {
        "version": "31",
        "creator": "suno-ai live session",
        "creatorversion": "1.3.0-alpha.1",
        "type": "song",
    })
    ET.SubElement(root, "head", {
        "bpm": str(int(bpm)),
        "timesig_numerator": "4",
        "timesig_denominator": "4",
        "mastervol": "100",
        "masterpitch": "0",
    })
    song = ET.SubElement(root, "song")
    tc = ET.SubElement(song, "trackcontainer", {
        "type": "song", "width": "600", "x": "0", "y": "0",
        "maximized": "1", "visible": "1",
    })

    track_count = 0
    for bank in banks:
        track_plans = plan_tracks(bank)
        for plan in track_plans:
            tc.append(_build_afp_track(plan, notes=[], clip_len=192, midi_input=True))
            track_count += 1

    _indent(root)
    tree = ET.ElementTree(root)
    tree.write(str(output_mmp), encoding="UTF-8", xml_declaration=True)

    return output_mmp


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python -m suno_ai.live.lmms_builder <midi_file> <bank_manifest> [<bank_manifest>...]")
        sys.exit(1)

    midi_file = sys.argv[1]
    bank_paths = sys.argv[2:]
    banks = [Bank.from_json(p) for p in bank_paths]

    output = Path("output/captures") / f"{Path(midi_file).stem}_session.mmp"
    result = build_project(banks, midi_file, output, bpm=135)
    print(f"Built: {result}")
    total_tracks = sum(len(plan_tracks(b)) for b in banks)
    print(f"  Banks: {len(banks)}")
    print(f"  Total instrument tracks: {total_tracks}")
    print(f"  MIDI source: {midi_file}")
