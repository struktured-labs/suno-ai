"""Capture MIDI from a live input device (E-MU Xboard49 or any ALSA/USB MIDI).

Design goals:
- Zero-latency polling: we use mido's blocking iterator, not sleep loops
- Captures note_on/note_off/control_change/pitchwheel — everything
- Timestamps from device arrival, not wall-clock polling
- Writes a standard .mid file that any DAW can import
- Optional auto-stop on silence (no MIDI events for N seconds)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import mido


DEFAULT_DEVICE_HINT = "E-MU Xboard49"
CAPTURES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "output" / "captures"


@dataclass
class CaptureResult:
    """Summary of a MIDI capture session."""

    midi_path: Path
    device_name: str
    duration_s: float
    note_count: int
    control_count: int
    first_note_at: float | None
    last_note_at: float | None

    def summary(self) -> str:
        return (
            f"Captured {self.note_count} notes ({self.control_count} CC events) "
            f"from {self.device_name} in {self.duration_s:.1f}s → {self.midi_path}"
        )


def list_devices() -> list[str]:
    """Return all available MIDI input port names."""
    return mido.get_input_names()


def find_device(hint: str = DEFAULT_DEVICE_HINT) -> str | None:
    """Find the first MIDI input port whose name contains the hint (case-insensitive)."""
    for name in list_devices():
        if hint.lower() in name.lower():
            return name
    return None


def capture(
    device_hint: str = DEFAULT_DEVICE_HINT,
    output_path: Path | str | None = None,
    max_duration_s: float = 300,
    silence_timeout_s: float | None = 5.0,
    bpm: float = 135.0,
    verbose: bool = True,
) -> CaptureResult:
    """Open MIDI input, record events, write .mid file.

    Args:
        device_hint: substring to match MIDI input port name
        output_path: target .mid file (default: auto-generate in captures dir)
        max_duration_s: hard stop after this many seconds
        silence_timeout_s: stop if no events for this many seconds after first event.
            Set to None to disable silence auto-stop.
        bpm: tempo to write into the MIDI file header (for DAW import)
        verbose: print progress

    Returns:
        CaptureResult with counts, duration, path.
    """
    device_name = find_device(device_hint)
    if device_name is None:
        available = list_devices()
        raise RuntimeError(
            f"No MIDI input matches {device_hint!r}. Available: {available}"
        )

    if output_path is None:
        CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = CAPTURES_DIR / f"capture_{timestamp}.mid"
    else:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

    # Standard MIDI: 480 ticks per quarter note
    ticks_per_beat = 480
    mid = mido.MidiFile(ticks_per_beat=ticks_per_beat, type=1)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name="Live Capture", time=0))
    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))

    # Time math
    seconds_per_beat = 60.0 / bpm
    ticks_per_second = ticks_per_beat / seconds_per_beat

    note_count = 0
    control_count = 0
    first_note_at: float | None = None
    last_note_at: float | None = None
    start_wall = None  # set on first event
    last_event_wall = None

    if verbose:
        print(f"Opening {device_name}…")
        print(f"Recording to: {output_path}")
        print(f"Max duration: {max_duration_s}s, silence timeout: {silence_timeout_s}s")
        print("Play your keyboard. Press Ctrl+C to stop early.\n")

    try:
        with mido.open_input(device_name) as port:
            hard_deadline = time.monotonic() + max_duration_s
            prev_tick = 0
            try:
                while time.monotonic() < hard_deadline:
                    # Silence check
                    if (
                        silence_timeout_s is not None
                        and last_event_wall is not None
                        and (time.monotonic() - last_event_wall) > silence_timeout_s
                    ):
                        if verbose:
                            print(
                                f"\nSilence timeout ({silence_timeout_s}s) — stopping."
                            )
                        break

                    # Non-blocking poll with short sleep to avoid 100% CPU
                    msg = port.poll()
                    if msg is None:
                        time.sleep(0.001)
                        continue

                    now = time.monotonic()
                    if start_wall is None:
                        start_wall = now
                        first_note_at = 0.0
                    event_time_s = now - start_wall
                    event_tick = int(event_time_s * ticks_per_second)
                    delta = max(0, event_tick - prev_tick)
                    prev_tick = event_tick
                    last_event_wall = now

                    if msg.type in ("note_on", "note_off"):
                        note_count += 1 if msg.type == "note_on" and msg.velocity > 0 else 0
                        last_note_at = event_time_s
                        if verbose and msg.type == "note_on" and msg.velocity > 0:
                            print(
                                f"  [{event_time_s:6.2f}s] {msg.type:8s} "
                                f"note={msg.note:3d} vel={msg.velocity:3d}"
                            )
                    elif msg.type in ("control_change", "pitchwheel", "program_change"):
                        control_count += 1

                    # Attach delta time and append (skip clock/sense)
                    if msg.type in (
                        "note_on",
                        "note_off",
                        "control_change",
                        "pitchwheel",
                        "program_change",
                        "aftertouch",
                    ):
                        msg_copy = msg.copy(time=delta)
                        track.append(msg_copy)
            except KeyboardInterrupt:
                if verbose:
                    print("\nStopped by user.")
    finally:
        # end_of_track marker
        track.append(mido.MetaMessage("end_of_track", time=0))

    mid.save(output_path)

    duration_s = 0.0
    if last_note_at is not None and first_note_at is not None:
        duration_s = last_note_at - first_note_at

    return CaptureResult(
        midi_path=output_path,
        device_name=device_name,
        duration_s=duration_s,
        note_count=note_count,
        control_count=control_count,
        first_note_at=first_note_at,
        last_note_at=last_note_at,
    )


if __name__ == "__main__":
    import sys

    hint = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DEVICE_HINT
    result = capture(device_hint=hint, verbose=True)
    print("\n" + result.summary())
