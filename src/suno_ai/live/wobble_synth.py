"""Real-time wobble bass synth — E-MU Xboard49 via MIDI.

Vectorized numpy audio generation. Parameters from Seemz Legit spectral analysis.
"""

from __future__ import annotations

import threading
import time
import sys

import mido
import numpy as np
import sounddevice as sd

from .midi_capture import find_device, DEFAULT_DEVICE_HINT

SR = 44100
BLOCK = 512              # bigger block = more time to compute

# Seemz Legit profile
LFO_RATE = 7.2
FILTER_BASE = 200.0
FILTER_TOP = 1200.0      # tighter range — less wobble masking pitch
RESONANCE = 1.8
FM_IDX = 0.15            # subtle FM, less metallic
TRANSPOSE = 0            # user has octave buttons


class WobbleSynth:
    def __init__(self):
        self.voices: dict[int, dict] = {}
        self.lfo_phase = 0.0
        self.fb0 = 0.0
        self.fb1 = 0.0
        self.lock = threading.Lock()

    def note_on(self, note: int, vel: int):
        freq = 440.0 * (2.0 ** ((note + TRANSPOSE - 69) / 12.0))
        with self.lock:
            self.voices[note] = {
                "freq": freq, "vel": vel / 127.0,
                "cp": 0.0, "mp": 0.0, "dp": 0.0, "sp": 0.0,
                "t": time.monotonic(),
            }

    def note_off(self, note: int):
        with self.lock:
            self.voices.pop(note, None)

    def all_off(self):
        with self.lock:
            self.voices.clear()
            self.fb0 = self.fb1 = 0.0

    def _render(self, frames: int) -> np.ndarray:
        now = time.monotonic()
        with self.lock:
            # Auto-kill notes stuck longer than 5 seconds
            stuck = [k for k, v in self.voices.items() if now - v.get("t", now) > 5.0]
            for k in stuck:
                del self.voices[k]
            vlist = list(self.voices.values())

        if not vlist:
            self.fb0 = self.fb1 = 0.0
            return np.zeros(frames, np.float32)

        n = np.arange(frames, dtype=np.float64)
        dt = 1.0 / SR
        out = np.zeros(frames, np.float64)

        for v in vlist:
            f = v["freq"]

            # FM modulator (3rd harmonic)
            mf = f * 3.0
            mp = v["mp"] + mf * n * dt
            fm = np.sin(2 * np.pi * mp) * FM_IDX

            # Carrier saw with phase modulation
            cp = v["cp"] + f * n * dt
            saw1 = 2.0 * ((cp + fm) % 1.0) - 1.0

            # Detuned saw
            dp = v["dp"] + (f + 0.5) * n * dt
            saw2 = 2.0 * (dp % 1.0) - 1.0

            # Sub sine (octave down)
            sp = v["sp"] + (f / 2) * n * dt
            sub = np.sin(2 * np.pi * sp)

            out += (saw1 * 0.25 + saw2 * 0.15 + sub * 0.7) * v["vel"]

            # Update phases for next block
            v["cp"] = float((v["cp"] + f * frames * dt) % 1e6)
            v["mp"] = float((v["mp"] + mf * frames * dt) % 1e6)
            v["dp"] = float((v["dp"] + (f + 0.5) * frames * dt) % 1e6)
            v["sp"] = float((v["sp"] + (f / 2) * frames * dt) % 1e6)

        # LFO
        lfo_n = self.lfo_phase + LFO_RATE * n * dt
        self.lfo_phase = float((self.lfo_phase + LFO_RATE * frames * dt) % 1e6)
        lfo = (np.sin(2 * np.pi * lfo_n) + 1.0) / 2.0
        cutoff = FILTER_BASE + (FILTER_TOP - FILTER_BASE) * lfo

        # Filter (per-sample, can't avoid)
        filt = np.zeros(frames, np.float64)
        b0, b1 = self.fb0, self.fb1
        for i in range(frames):
            fc = 2.0 * np.sin(np.pi * min(cutoff[i], SR * 0.45) / SR)
            fb = RESONANCE * (1.0 - 0.15 * fc * fc)
            b0 += fc * (out[i] - b0 + fb * (b0 - b1))
            b1 += fc * (b0 - b1)
            b0 = max(-5.0, min(5.0, b0))
            b1 = max(-5.0, min(5.0, b1))
            filt[i] = b1
        self.fb0, self.fb1 = b0, b1

        return np.tanh(filt * 0.8).astype(np.float32)

    def callback(self, outdata, frames, time_info, status):
        outdata[:, 0] = self._render(frames)


def render_midi(midi_path: str, output_wav: str, lfo_rate: float = 7.2) -> str:
    """Render a .mid file through the wobble synth → WAV. Exact same sound as live."""
    global LFO_RATE
    LFO_RATE = lfo_rate

    mid = mido.MidiFile(midi_path)
    # Convert to absolute-time event list
    events = []
    for track in mid.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type in ("note_on", "note_off", "control_change"):
                abs_s = mido.tick2second(abs_tick, mid.ticks_per_beat, mido.bpm2tempo(140))
                events.append((abs_s, msg))
    events.sort(key=lambda x: x[0])

    if not events:
        print("No MIDI events found")
        return output_wav

    total_s = events[-1][0] + 2.0  # 2s tail
    total_samples = int(total_s * SR)

    synth = WobbleSynth()
    # Render in chunks, applying events at the right time
    chunk = 512
    audio = np.zeros(total_samples, dtype=np.float32)
    event_idx = 0
    for pos in range(0, total_samples, chunk):
        current_s = pos / SR
        # Apply all events up to this point
        while event_idx < len(events) and events[event_idx][0] <= current_s:
            _, msg = events[event_idx]
            if msg.type == "note_on" and msg.velocity > 0:
                synth.note_on(msg.note, msg.velocity)
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                synth.note_off(msg.note)
            elif msg.type == "control_change" and msg.control == 1:
                LFO_RATE = 0.5 + (msg.value / 127.0) * 14.0
            event_idx += 1
        frames = min(chunk, total_samples - pos)
        audio[pos:pos + frames] = synth._render(frames)

    import soundfile as sf
    sf.write(output_wav, audio, SR)
    print(f"Rendered: {output_wav} ({total_s:.1f}s)")
    return output_wav


def run(device_hint: str = DEFAULT_DEVICE_HINT, lfo_rate: float = 7.2):
    global LFO_RATE
    LFO_RATE = lfo_rate

    device_name = find_device(device_hint)
    if not device_name:
        from .midi_capture import list_devices
        print(f"No MIDI: {list_devices()}")
        sys.exit(1)

    synth = WobbleSynth()

    print(f"=== Wobble Bass (Seemz Legit) ===")
    print(f"  MIDI: {device_name}")
    print(f"  Transpose: {TRANSPOSE} semitones (play mid keyboard for bass)")
    print(f"  LFO: {LFO_RATE} Hz | Filter: {FILTER_BASE:.0f}-{FILTER_TOP:.0f} Hz")
    print(f"  Mod wheel = LFO speed | Ctrl+C = quit\n")

    stream = sd.OutputStream(
        samplerate=SR, blocksize=BLOCK, channels=1,
        dtype="float32", callback=synth.callback,
    )
    stream.start()

    try:
        with mido.open_input(device_name) as port:
            for msg in port:
                if msg.type == "note_on" and msg.velocity > 0:
                    freq = 440.0 * (2.0 ** ((msg.note + TRANSPOSE - 69) / 12.0))
                    synth.note_on(msg.note, msg.velocity)
                    print(f"  ON  {msg.note:3d} → {freq:.1f} Hz")
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    synth.note_off(msg.note)
                    print(f"  OFF {msg.note:3d}")
                elif msg.type == "pitchwheel":
                    # Pitch wheel: -8192 to 8191 → 0.5-14.5 Hz
                    LFO_RATE = 0.5 + ((msg.pitch + 8192) / 16383.0) * 14.0
                    print(f"  LFO: {LFO_RATE:.1f} Hz (pitch wheel)")
                elif msg.type == "control_change" and msg.control in (1, 74):
                    # Mod wheel (CC1) or brightness (CC74)
                    LFO_RATE = 0.5 + (msg.value / 127.0) * 14.0
                    print(f"  LFO: {LFO_RATE:.1f} Hz (CC{msg.control})")
                elif msg.type == "control_change" and msg.control not in (1, 64, 74, 120, 123):
                    # Log ANY other CC so we can find the right knob
                    print(f"  CC{msg.control} = {msg.value}")
                elif msg.type == "control_change" and msg.control == 64:
                    if msg.value == 0:
                        synth.all_off()
                        print(f"  SUSTAIN OFF")
                elif msg.type == "control_change" and msg.control in (120, 123):
                    synth.all_off()
                elif msg.type == "aftertouch":
                    # Channel aftertouch → LFO depth
                    LFO_RATE = 0.5 + (msg.value / 127.0) * 14.0
                    print(f"  LFO: {LFO_RATE:.1f} Hz (aftertouch)")
    except KeyboardInterrupt:
        print("\nDone.")
    finally:
        stream.stop()


if __name__ == "__main__":
    lfo = float(sys.argv[1]) if len(sys.argv) > 1 else 7.2
    hint = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_DEVICE_HINT
    run(device_hint=hint, lfo_rate=lfo)
