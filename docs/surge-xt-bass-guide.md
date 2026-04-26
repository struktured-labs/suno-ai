# Surge XT Bass Preset Guide

TLDR for dubstep bass sound design in Surge XT. Each style maps to specific synth settings.

## How Wobble Bass Works

Three ingredients:
1. **Oscillator** — the raw waveform (saw, sine, square)
2. **Filter** — shapes the brightness (low-pass cuts treble, high-pass cuts bass)
3. **Modulation** — something moves the filter over time (LFO, envelope, step seq)

That's it. Every dubstep bass is some combination of these three.

## The Filter is Everything

| Filter Type | Sound | Use For |
|---|---|---|
| LP 24 (low pass) | Removes treble, keeps bass | Classic wobble, reese, sub |
| BP (bandpass) | Keeps only a frequency band | Growl, riddim vowel, mid-range focus |
| HP (high pass) | Removes bass, keeps treble | Tear bass, risers, DnB crossover |

**Cutoff** = where the filter cuts. Low = dark/muffled. High = bright/open.
**Resonance** = boost at the cutoff point. Low = smooth. High = screamy/acidic.

## Modulation Modes

| Mode | What Happens | Feel |
|---|---|---|
| **LFO → Filter** | Filter opens/closes rhythmically | Wub-wub-wub (classic wobble) |
| **Envelope → Filter** | Filter opens on keypress, closes over time | One-shot bass hit (acid, stab) |
| **Step Seq → Filter** | Filter follows a programmed rhythm | Rhythmic pattern bass |
| **No modulation** | Filter stays where you set it | Static tone (sub bass, pad) |

### LFO Settings That Matter

- **Rate** = wobble speed. 4 Hz = chill dubstep, 7 Hz = Seemz Legit, 15+ Hz = growl/neuro
- **Keytrigger ON** = wub restarts each note (consistent). OFF = free-running (organic but unpredictable)
- **Start Phase = bottom** = note starts bassy. Top = starts bright/trebly (usually wrong)
- **Shape**: Sine = smooth wub. Square = choppy on/off. Triangle = sharper wub.

## Bass Styles → Surge XT Settings

### Classic Wobble (Seemz Legit, Skream, Benga)
```
Osc 1:    Saw
Filter:   LP 24, Cutoff mid-low, Resonance ~50%
LFO:      Sine, 4-8 Hz → Filter Cutoff
Character: The original dubstep wub. Smooth, deep, rolling.
```

### Reese Bass (Noisia, Phace, Bad Company)
```
Osc 1:    Saw
Osc 2:    Saw, detuned +0.1 semitones
Octave:   -1 (one down)
Filter:   LP 24, Cutoff low, Resonance ~30%
LFO:      Very slow (1-2 Hz), subtle movement
Character: Dark, thick, detuned. The bass that fills a room.
```

### Growl Bass (Skrillex, Virtual Riot, Zomboy)
```
Osc 1:    Saw (carrier)
Osc 2:    Saw, octave up (modulator)
FM:       2>1, depth ~12
Filter:   BP (bandpass), mid cutoff, Resonance ~70%
LFO:      5-8 Hz → Filter Cutoff
Character: Aggressive, mid-range, in-your-face. The brostep sound.
```

### Sub Bass (foundation for everything)
```
Osc 1:    Sine
Octave:   -1
Filter:   Off (or LP very open)
LFO:      None
Character: Pure low-end weight. Layer under other bass sounds.
```

### Acid Bass (303 squelch)
```
Osc 1:    Saw
Filter:   LP 24, Cutoff very low, Resonance 80%+
Envelope: Fast attack, medium decay, low sustain → Filter Cutoff
LFO:      None (envelope does the work)
Character: Squelchy, screamy filter sweep on each note. No wobble — one sweep per hit.
```

### Neuro Bass (KOAN Sound, Noisia, Culprate)
```
Osc 1:    Saw (carrier)
Osc 2:    Saw, octave up (mod 1)
Osc 3:    Saw, 2 octaves up (mod 2)
FM:       3>2>1, depth ~18 (extreme)
Filter:   LP 24, mid cutoff
LFO:      Fast (15+ Hz), moderate depth
Character: Chaotic, metallic, alien. FM creates unpredictable harmonics.
```

### Foghorn Bass (Rusko, Caspa)
```
Osc 1:    Saw, 4+ unison voices, wide detune
Octave:   -1
Filter:   LP 24, mid-low cutoff, Resonance ~40%
LFO:      Slow (2 Hz), deep sweep
Character: Massive, wide, detuned stabs. The "BWAAAA" sound.
```

### Riddim Vowel (Subtronics, Virtual Riot riddim)
```
Osc 1:    Saw
Filter:   BP (bandpass), mid cutoff, Resonance ~80%
LFO:      8 Hz → Filter Cutoff
Envelope: Quick decay, low sustain
Character: Short, punchy, sounds like robot talking. "Yoi" bass.
```

### Psystep Bass (psychedelic dubstep)
```
Osc 1:    Saw
Osc 2:    Saw, +7 semitones (fifth interval)
Octave:   -1
Filter:   LP 24, mid-low cutoff
LFO:      4 Hz, deep, with analog drift
Character: Deep, rolling, hypnotic. The fifth creates psychedelic tension.
```

### Tear Bass (DnB crossover)
```
Osc 1:    Saw
FM:       2>1, depth ~8
Filter:   HP (high pass), mid cutoff, Resonance ~60%
LFO:      Very fast (20+ Hz) → Filter Cutoff
Envelope: Quick decay
Character: Ripping, tearing paper sound. High-energy, aggressive.
```

## Quick Reference: What to Tweak

| Want more... | Turn up... |
|---|---|
| Darkness | Filter Cutoff down |
| Brightness | Filter Cutoff up |
| Screamy acid | Resonance up |
| Thickness | Add Osc 2 with detune |
| Sub weight | Osc octave -1 or -2 |
| Wobble speed | LFO Rate up |
| Metallic/alien | FM Depth up |
| Width | Unison voices + detune |
| Punch | Amp envelope decay shorter |

## Presets Included

All presets in `~/Documents/Surge XT/Patches/Struktured Bass/`:

| Preset | Style | LFO | Key Feature |
|---|---|---|---|
| SL Classic Wobble | UK Dubstep | 7 Hz sine | The standard wub |
| SL Reese Bass | Dark DnB/Dubstep | Slow drift | Detuned saws |
| SL Growl Bass | Brostep | 5 Hz + FM | Mid-range aggression |
| SL Sub Bass | Foundation | None | Clean sine weight |
| SL Acid Bass | Acid Dubstep | Envelope only | Squelchy one-shot |
| SL Neuro Bass | Neuro | 15 Hz + heavy FM | Chaotic alien |
| SL Foghorn Bass | Classic Dubstep | 2 Hz slow | Massive detuned stabs |
| SL Riddim Vowel | Riddim | 8 Hz + BP filter | Robot vowels |
| SL Psystep Bass | Psychedelic | 4 Hz + fifth | Hypnotic rolling |
| SL Tear Bass | DnB Crossover | 20 Hz + HP | Ripping paper |

## Processing Chain (stages 2-10)

Raw oscillator+filter is only stage 1. The "Suno sound" has processing baked in. Each preset now includes:

### Waveshaper (built-in distortion)
| Type | Sound | Used In |
|---|---|---|
| Off | Clean, pure | Sub Bass only |
| Soft clip | Warm saturation, adds harmonics | Most presets |
| Hard clip | Aggressive, harsh | Growl, Tear |
| Asymmetric | Unpredictable, odd harmonics | Neuro |

**Drive** = how much saturation. 6 = subtle warmth, 12 = moderate, 18+ = heavy.

### Feedback
Internal oscillator feedback adds metallic/complex character. 0 = clean, 0.1 = subtle, 0.3 = aggressive.

### Character (global tone)
| Setting | Effect | Used For |
|---|---|---|
| Warm | Rolls off highs | Wonk Calibrated, Reese, Sub, Psystep |
| Neutral | No coloring | Classic Wobble, Acid, Foghorn, Riddim |
| Bright | Boosts presence | Seemz Legit, Growl, Neuro, Tear |

### Why this matters
Seemz Legit analysis: crest factor 9.4dB (moderately compressed), spectral rolloff 451Hz (bright).
Wonk Calibrated analysis: crest factor 9.5dB (similar compression), rolloff 241Hz (very dark), essentially mono.

Both have ~9.6 Hz LFO rate but completely different character due to processing.

## Installation

Surge XT LV2 installed to `~/.lv2/Surge XT.lv2/`. Required a one-line fix to `dsp.ttl` — marking audio input ports as `lv2:connectionOptional` so LMMS recognizes it as an instrument (not an effect).

Works in:
- **Surge XT standalone** — for sound design and jamming
- **LMMS** — as LV2 instrument plugin (edit MIDI + hear + render)
