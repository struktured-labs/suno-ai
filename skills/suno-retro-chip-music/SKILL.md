---
name: "suno-retro-chip-music"
description: "Use when a Game Boy, GBC, NES or SNES project (Quintra, Cowardly Irregular, Trinea DX, Penta Dragon DX, Ultima ROV DX, Mega Man SNES DX, or a new one) needs original in-game music composed with Suno and arranged for real console sound hardware: Xvfb Turnstile-clearing Suno stem/MIDI export, Expressive Melody v3 arrangement, 8-game hardware-measured Game Boy Legends arranging playbook, SameBoy 16-bit listening renders, and #1528-gated music-only verification."
---
# Suno → retro chip music (GB/GBC, NES, SNES)

Suno writes the melody and the arc; a person or a coding lane arranges it for the hardware. Suno never produces console-legal audio directly, so its output is re-voiced into the game's music driver. The trick is to **make the Suno take as pure as possible** and then **arrange with a real console ear** — clear channel hierarchy, tight 16th-grid phrasing, expressive envelopes/duty/vibrato, hardware-authentic drums, and clean 16-bit hardware-accurate listening renders.

> **Astra takeover:** start with [`docs/HANDOFF-ASTRA.md`](../../docs/HANDOFF-ASTRA.md) for the verified Expressive v5 GBC rollout, file locations, reproduction steps and next R&D priorities. v5 arranging rules are in §5.15.

## 0. Ground rules
- Use the owner's paid Suno plan (commercial rights require a paid plan active at generation time). Make several takes per cue.
- Reuse existing Suno tooling. Never print, log or commit `SUNO_COOKIE`, `CLERK_CLIENT`, `CLERK_SESSION_ID`, or API keys.
- Read-only on other projects' repos. Work in the target project's own worktree plus a persistent artifacts dir (never `/tmp` on blackmage).
- Heavy Python (Demucs, Chromium/Playwright, emulator renders) under `systemd-run --user --scope -p MemoryMax=6G`.
- Keep raw Suno takes as reference artifacts; publish only the hardware-arranged renders unless a reference is clearly labeled.
- Check each hook for near-copies of famous themes ("Mega Man style" prompts can pull real melodies).
- Exports cost money/quota: Suno's 12-stem auto split is ~50 credits and one monthly download per song. Budget takes and check `/api/billing/info/` before extracting.

## 1. Existing Suno tooling (blackmage, user struktured)
| Tool | What it is | How to call |
|---|---|---|
| `~/projects/suno-ai` | Main pipeline: patchright + cookie session on suno.com, silent Clerk JWT refresh (`browser.refresh_suno_cookie_if_stale()`), manifest, audit, postprocess | `cd ~/projects/suno-ai && source setenv.sh && uv run suno batch <id> -t "Title" -s "<style>" --instrumental -n 6 --format mp3`. Output in `output/`, manifest `data/manifest.json`. |
| artifacts stems driver | `~/projects/quintra-artifacts/suno-chip/stems_driver.py` — extracts, unlocks and downloads MP3 + per-stem `.mid`; patched for Suno's Dec 2026 song page | `SUNO_HEADED=1 xvfb-run -a --server-args="-screen 0 1600x1000x24" uv run python ~/projects/quintra-artifacts/suno-chip/stems_driver.py <clip_id> <dest>` (under `MemoryMax=6G`); re-run with `--have-stems` if the download step misses. |
| expressive melody v3 | `retro_chip_music/melody.py` + `melody-v3/build_v3.py` (Quintra branch `rcm/briar-expressive-driver`, `72b542e47`) + `briar-suno-midi/render/` | Pedal-aware DP lead tracker, 16th-grid snapping, CH2 lead upfront, CH1 quiet counterpoint/pedal, pulsing 8th CH3 wave bass, `#1459`/`#1503` CH4 drum kit, `#1568` bar dynamics. |
| SameBoy 16-bit audio renderer | `~/projects/quintra-artifacts/suno-chip/briar-suno-midi/sameboy-ab/` (`sbhost`, `sbhost.c`, libretro core) | **Always use SameBoy 16-bit for published listening MP3s.** Never publish PyBoy 2.7.0 audio renders (PyBoy forces every 801st sample at 48 kHz to `0` → 60 Hz click buzz + 8-bit 53-level quantization hiss, adding ~42% >8 kHz noise). |
| GB APU tracer & legends playbook | `~/projects/quintra-artifacts/suno-chip/gb-legends/` + `gb-legends-playbook.md` | Headless SameBoy APU register-write tracer for measuring real GB/GBC ROMs (8 classics measured) and auditing our own renders. |
| take scoring / conversion | `suno-chip/score_takes.py`, `suno_midi_to_ir.py`; branch scripts `scripts/suno_ir_to_theme.py`, `scripts/render_suno_pilot.py` | see checklist |
| `~/projects/suno-ai/tools/quintra` + `~/.claude/skills/gb-hum` | Fallback: audio → pitch (pyin) → quantize/scale-snap → Song IR → GB preview | `uv run --with librosa,click,numpy python -m tools.quintra.cli compose in.wav --scene X --bpm N --key Am --out out/` |
| `~/projects/cowir-*/tools/suno_gen.py` | API-provider path (aimlapi / sunoapi.org) | fallback only with the owner's OK |
| `~/projects/suno-api` | Next.js wrapper + 2Captcha | last resort, owner's OK |

## 2. Sparse-prompt template
Style field (instrumental on, no lyrics):

    <console> chiptune, <genre/role> theme, instrumental, sparse <N>-voice arrangement:
    one clear <lead timbre> lead melody, simple <bass timbre> bass line, light <drum timbre> drums,
    [one fast arpeggio counter line], no pads, no reverb, no chorus, no vocals, no layering,
    dry, steady <BPM> bpm, <key/mode>, iconic memorable hook, <arc: opens strong, builds to <climax>>

Rules that matter:
- Name the voice count and every voice. Anything not named tends to become a pad.
- Ban the wash explicitly: "no pads, no reverb, dry".
- Fix the tempo ("steady 160 bpm"); tempo drift breaks quantization.
- State the arc in words (intro hook → build → climax) so boss cues don't loop flat or peter out.
- Generate 6–10 takes; rank by hook strength, escalation and transcribability.

Pilot result (Dec 16, 2026): the prompt held tempo and minor key in all 8 takes, and all were instrumental. "Sparse 4-voice" held in only 1 of 8; the rest came back with 6–11 stems (vocals, brass, guitar, FX). Since stems are split anyway, pick the take whose lead stem is clean rather than expecting Suno to obey the voice count.

### Per-console tweaks
| Target | Voices to request | Timbre words | Extra |
|---|---|---|---|
| GB / GBC | 4: square lead, square arpeggio, soft wave bass, noise drums | "Game Boy, square wave 12.5/25/50% duty, 4-bit wave bass, noise hi-hat/snare" | chords become arpeggios |
| NES (2A03) | 5: two pulse, triangle bass, noise drums, optional DPCM kick | "NES 2A03, pulse leads, triangle bass, noise percussion, Sunsoft/Capcom style" | triangle has no volume control |
| SNES (SPC700) | ≤8 sample voices | "SNES 16-bit, sampled lead, slap bass, brass stabs, light echo" | still ban pads; modest echo (64 KB ARAM) |

## 3. Getting the notes: Suno's own MIDI first (with Xvfb Turnstile fix)
1. **Refresh auth silently:** `cd ~/projects/suno-ai && source setenv.sh && uv run python -c "from suno_ai.browser import refresh_suno_cookie_if_stale; refresh_suno_cookie_if_stale()"`. No manual `suno login` needed while Clerk session is alive.
2. **Clear Turnstile automatically via Xvfb (no manual click needed):** Pure headless Chromium fails Cloudflare Turnstile on Extract/Create, **but running headed inside Xvfb passes Turnstile automatically**:
   ```bash
   systemd-run --user --scope -p MemoryMax=6G \
     env SUNO_HEADED=1 PYTHONUNBUFFERED=1 \
     xvfb-run -a --server-args="-screen 0 1600x1000x24" \
     uv run python ~/projects/quintra-artifacts/suno-chip/stems_driver.py <clip_id> <dest_dir>
   ```
   (Same `SUNO_HEADED=1 xvfb-run -a --server-args="-screen 0 1600x1000x24"` wrapper works for `uv run suno stems-download --extract`.) Never use captcha solvers or paid API providers without the owner's OK.
3. Run the batch with one prompt and `-n 6` or more. **Downloads are metered:** collect take IDs from the feed and check `/api/billing/info/` (`credits_left`, monthly downloads, `additional_download_remaining`) before extracting.
4. **Suno MIDI beats Demucs + Basic Pitch for melody continuity:** Validated on Briar Crown (`091a9cd7`), Suno's per-stem `.mid` (`Synth.mid + Keyboard.mid` for lead/CH1, `Bass.mid <= 55` for CH3) cut ≥5th leaps from **14.5% → 6.5%**, octave jumps **14 → 1**, stolen lower-note drops **6.2% → 1.1%**, and lifted lead song coverage **85.5% → 96.6%**.
5. **Compensate MP3 lead-in padding on Suno MIDI:** Shift Suno stem MIDIs by **`+31.5 ms`** (or measure median grid offset against the WAV beat grid) to cancel MP3 encoder delay before quantizing — this tightens 16th-grid IQR to <10 ms with **0** off-grid 32nd flams.
6. **Reduce polyphonic stems cleanly:** Suno's `.mid` files contain chords/octave doubles. Use a **pedal-aware dynamic-programming (DP) lead tracker** (`retro_chip_music/melody.py`, `hold_by="stem"`) instead of naive highest-note grabs so CH2 stays locked onto the true vocal/synth melody and never dips onto tapped pedal/accompaniment notes. Drop ghost notes under 50 ms.
7. **Fallback when download quota is tight:** Demucs 4-stem separation + Basic Pitch/pyin fed into the same Melody v3 DP lead tracker + 16th-grid snapper (`v3g` path) still hits ~90% shippable quality when Suno MIDI downloads aren't spent.

## 4. Arranging for the hardware (Expressive Melody v3 methodology)
- **Read the driver first.** Know what the console driver supports (Quintra's expressive `music_fx.c` on `rcm/briar-expressive-driver` supports bit-7 articulation/retrigger, per-bar style & dynamics `#1568`, delayed CH2 vibrato on sustained notes, chiptune CH1 arpeggios/plucks, and the `#1459`/`#1503` CH4 drum kit).
- **Enforce clear channel hierarchy (lead on top):**
  - **CH2 (Lead):** Volume 15, bold **50% / 25% duty contrast** across sections, delayed vibrato on held notes, clean staccato/legato articulation. Verify per-channel RMS so **CH2 beats CH3 bass by +3 to +4.5 dB** (if bass is louder than lead, the hook vanishes).
  - **CH1 (Harmony / Counter / Pedal):** Keep deliberately quieter and thinner (12.5% or 25% duty, decaying plucks or tight fast arpeggios) underneath CH2 so it adds motion and width without stealing the melody.
  - **CH3 (Wave Bass):** Pulsing 8th-note or rhythmically articulated bass with a crisp gate (~7 frames on GBC) so notes punch and breathe instead of droning as a flat wall.
  - **CH4 (Noise Drums):** Always preserve the tuned `#1459`/`#1503` kick/snare/hat kit and groove fidelity (target Drums F1 ≥ 0.99).
- **Snap cleanly to the 16th grid (with cart clock compensation):** Measure exact BPM and phase offset against the console's frame rate (~59.7275 Hz on GB/GBC) so onsets land squarely on 16th-note rows with **0 unintended off-grid attacks**.
- **Move phrases, not individual notes:** Shift each bar by whole octaves as one phrase before folding stray notes so melodic contour stays intact.
- **Section dynamics & loop seam:** Keep `#1568` per-bar energy arc (intro hook → build → apex → clean loop seam) and verify Normal + LOW HP / frantic variants both pass without clipping or DC offset.

### Upstream arranger rules (sustain, per-note dynamics, CH1 flavor)
Apply these three rules while writing the score, before the listening checks in §§5.7–5.14.

- **Audio-guided sustain recovery & duration-aware envelopes (preventing note truncation):**
  - Cross-reference Suno MIDI note-offs on sustained synth, brass, guitar and string parts against the aligned audio stem's RMS energy tail. Compensate per-stem lag per §5.10, then hold the programmed gate until that stem's energy actually falls. Raw note-offs on these parts often arrive early.
  - Keep a sustained CH2 lead phrase locked through stray grace notes, ornaments and chord-tone blips so they cannot steal the channel mid-hold.
  - Select envelope decay pace and sustain encoding from note duration. On notes longer than two beats, use a slower decay or a held/swell envelope so audible sound lasts the full programmed gate (audible-time estimate in §5.7: `start_volume × pace / 64` seconds). On fast 16th-note runs, keep crisp plucks.
- **Per-note velocity mapping into hardware pulse volume & articulation (fixing flat or jumpy dynamics):**
  - Map each Suno MIDI velocity together with the local aligned stem RMS into per-note pulse initial volume (`NR12`/`NR22`, 0–15) and the decay pace or soft-accent flags the target driver supports. Keep `#1568` as the bar-level energy arc and overlay these per-note values on top of it.
  - Smooth `#1568` gain across barlines so inner-bar ghost notes, syncopated accents and phrase crescendos land without jumps greater than 5 dB at the bar boundary (§5.11).
  - Emit per-note dynamics only when the emitter, driver and gate decoder agree on the encoding (§5.7).
- **Bar-by-bar multi-stem salience & explicit CH1 flavor allocation (preserving flavor accompaniments):**
  - Score every available Suno melodic stem (synth, keys, guitar, brass, strings, arps, backing lines) bar by bar for melodic and rhythmic salience: counter-melody, signature arpeggio, call-and-response answer, chordal motion.
  - Assign CH1 in each section to the highest-salience non-lead flavor stem at arrangement time. Separate CH1 from CH2 by duty cycle, register and volume so CH2 stays ≥ +3 dB upfront over CH3 without masking the lead.

### Channel limits
| Target | Channel | Range / limits |
|---|---|---|
| GB/GBC | Pulse 1 (sweep), Pulse 2 | ~C3–C7 usable, A3–A6 comfortable; duty 12.5/25/50/75 |
| GB/GBC | Wave | 32 × 4-bit samples; bass ~C2–C5 |
| GB/GBC | Noise | drums only |
| NES | Pulse ×2 | A1–C8; duty 12.5/25/50/75 |
| NES | Triangle | ~A0–C7, no volume; bass |
| NES | Noise / DPCM | drums; DPCM samples |
| SNES | 8 BRR voices | 32 kHz, 64 KB ARAM shared with samples + echo |

### Drivers / formats
| Target | Options |
|---|---|
| GB/GBC | game's own engine, hUGEDriver (.uge), GBT Player, LSDj for sketching |
| NES | FamiStudio (MIDI import), FamiTracker / 0CC, game's own engine |
| SNES | AddmusicK (MML), N-SPC-based custom, tracker → SPC |

## 5. Game Boy Legends Arranging Playbook (Hardware-Measured)
Evidence: APU register writes captured with a headless SameBoy tracer (`~/projects/quintra-artifacts/suno-chip/gb-legends/gb-legends-playbook.md`) from **8 games** Carmelo owns: *Mega Man V*, *Final Fantasy Adventure*, *Penta Dragon*, *Ultima: Runes of Virtue*, *Castlevania: The Adventure*, *Zelda: Oracle of Ages*, *Super Mario Land*, and *Pokémon Green*. (1 frame = 1/59.7 s; a 16th note is ~6 frames at 150 BPM and ~7 frames at 125 BPM.)

### 5.1 Channel roles (the "4-channel illusion")
- Give each channel one clear job per section, and change jobs between sections:
  - *Mega Man V* stage: CH2 lead, CH1 quiet 16th chord arpeggio, CH3 bass ostinato, CH4 drums.
  - *Final Fantasy Adventure* title: CH2 lead, CH1 counter-line a 3rd–6th away, CH3 sustained bass, no drums.
  - *Penta Dragon* attract: high melody against a moving inner line 1–2 octaves below.
  - *Ultima ROV*: two pulses only, melody against broken chords.
- **Echo (~8 frames):** Copy the lead onto the other pulse ~8 frames late (120–150 ms), 1–3 volume steps quieter, optionally with a different duty. *Penta Dragon* does this on its title screen; *Castlevania: The Adventure* does it through an entire stage loop (CH2 lead v11, CH1 echo v5). Use for lyrical/spacious passages or a driving loop that needs width.
- **Doubling:** For a hook, play both pulses in near-unison with contrasting duties (*Castlevania* opening riff: CH2 25%, CH1 50%, 2–4 frames apart), or double one pulse with the wave channel (*Pokémon Green* title).
- **Parallel motion:** Move both pulses in the same rhythm at parallel intervals — *FFA* uses 3rds–6ths, *Pokémon* title 4ths/5ths (brass-section punch), and *Oracle of Ages* 6ths/7ths offset by 1 frame for a chorus effect.
- **Ostinato motor:** Let the accompaniment pulse carry a continuous fast figure (*MMV* 16th arp; *Oracle of Ages* 5-frame figure on CH2) while the other pulse holds a slow line or melody.
- **Role swap:** Reassign channels between sections — in *Oracle of Ages*, a pulse takes the octave bass while CH3 moves to a middle voice; in *Penta Dragon*, CH1 moves from a low ostinato to the high melody.

| Section type | Spare-pulse (CH1) job |
|---|---|
| Driving / boss | quiet 16th chord arp, or ~8-frame echo of the lead |
| Lyrical / held melody | echo ~8 frames late, or parallel 3rds/6ths |
| Hook / chorus | near-unison doubling with contrasting duty |
| Bridge | independent counter-line, or gated pedal restriking one note |
| Sparse verse | rests or sustained harmony notes |
| Transition | scale run or rising arp fill |

### 5.2 Duty-cycle grammar
- Separate lead and harmony by duty as well as volume (*FFA* lead 50% / harmony 25%; *Castlevania* lead 12.5% / echo 25%).
- Switch the lead's duty at section boundaries (*Castlevania* cycles 25% → 12.5% → 50%; *MMV* intro steps through all four settings).
- *Super Mario Land* puts both pulses on 50% and separates them purely by volume and rhythm (lead v9, gated pedal v6).
- **75% sounds identical to 25%**, so never treat it as a separate color.

### 5.3 Envelopes & articulation
- Never leave a pulse on flat sustain for a whole phrase. Use one articulation per role:
  - plucks for arps;
  - attack + decay with a mute gap before the next note for leads (*MMV*);
  - rising swell for lyrical leads (*FFA*);
  - two-stage attack: loud fast-decay chip, then same pitch retriggered softer (*Ultima ROV*).
- Pedal or ostinato notes should be short and gated, muted between hits (*Super Mario Land* CH1).

### 5.4 CH3 wave bass (and wave as harmony)
- Keep CH3 moving in volume — three hardware-measured methods:
  1. Toggle level between 100% and 50% (*MMV*).
  2. Start each note at 100% and drop to 50% ~11–12 frames in — fake decay (*Castlevania*).
  3. Swap between louder and quieter versions of the wave table every step without touching NR32 (*Oracle of Ages*).
- Or gate bass notes with rests by muting between hits (*Penta Dragon*).
- Bass motion: octave bounce (*Penta Dragon*, *Castlevania* E2/E3, D2/D3), oom-pah with low root + chord tone an octave-plus up (*Super Mario Land* C3/G4), root/fifth alternation (*Pokémon*), or stepwise ostinato (*MMV*, *Oracle of Ages*).
- CH3 can also play harmony: a 3rd above the lead (*Super Mario Land* opening), a middle-voice double (*Pokémon* title), or a middle voice while a pulse plays bass (*Oracle of Ages*).
- Keep one wave table per song unless a section deliberately changes color (or uses the *Oracle of Ages* loud/quiet pair).

### 5.5 CH4 noise drums & stereo
- Keep the `#1459`/`#1503` kit. Give each hit a defined length by writing a silent trigger after it (*Castlevania* cuts every hit to 1 frame).
- Typical grooves: *MMV* 16th hats + backbeat snare; *Castlevania* hats/snare/downbeat per bar; *Super Mario Land* bright ticks + 1 accent/bar; *Pokémon* fast crescendo tick rolls + accents; *Oracle of Ages* soft, washy low-volume noise as texture.
- Leave drums out of lyrical or title sections (*FFA*, *Ultima ROV*, *Oracle of Ages* last cue).
- Optional width: pan noise hits left/right sparingly (*Super Mario Land*, *Castlevania*, *Pokémon*).

### 5.6 Form, density & anti-patterns
- Make intros and transitions eventful (duty changes, scale runs, role swaps) and keep main loops steady; let lead phrases end on held notes while accompaniment keeps moving (*MMV*); match loop-end pickup to loop-start.
- **Anti-patterns to avoid:** all 4 channels sounding wall-to-wall with no rests/role changes; one static duty for the whole song or identical duty + volume on lead and harmony; flat-sustain pulses or flat ungated wave bass; literal block chords instead of arps/broken chords/parallel lines; harmony as loud as lead in the same register; constant drums in lyrical sections; 0–1 frame note-cut artifacts left in transcriptions.

### 5.7 Final listening pass for GBC song mode

**Start with a fair switch test.** Keep the original take, the previous cart render and the candidate. Align console row 0 to the fitted downbeat (`grid.t0` seconds into the take). Apply that offset once. A MIDI export latency correction belongs in transcription. Check an attack near the end as well as the first downbeat. For listening copies only, match integrated loudness with one constant gain per file, for example −19 LUFS with a −1.5 dBTP ceiling. Measure the encoded files again. Leave the cart dynamics intact and report any file that hits the ceiling.

**Separate timing, dynamics and harmony.** A near-perfect lead onset score can coexist with a missing chord change. Keep the previous render and the reference fixed. Compare complete loops on the same emulator, with identical sample rate, DC blocking and bar windows. Log each of the following independently.

- Compare decoded pitches, attack rows, holds, cuts and drum bytes before and after a dynamics edit. Check sounding notes in the emulator too. The IR can be correct while the DAC is silent.
- Measure per-bar RMS correlation against the take (`heard_r`, target ≥ 0.80). If the gain table follows the take but the audio does not, measure the actual render. Try a one or two step gain correction on outlying bars, preserve silence and re-render.
- At each take boundary compare normalized 12-bin pitch-class energy averaged over the two bars after it minus the two bars before it. Flag a cosine below 0.50 between the take and cart change vectors. Audition four bars around each flag. Percussion, overtones and key changes can all affect this number.
- For a missing chord change, first try replacing one existing CH1 attack per beat with a prominent tone from that beat of the take. Keep the nearest playable octave below CH2, avoid exposed semitone clashes and leave CH2, CH3 and CH4 events intact. Check the full phrase by ear before accepting an edit. Record any regressions alongside improvements.

**Shape the pulse voices.** Keep strong syncopations and held lead notes forward. Try softer attacks on weak subdivisions, and pull CH1 down a few volume steps where it crowds a CH2 attack. Let CH1 ring into a genuine lead rest. Measure CH2 against CH3 again. Only use per-note dynamics if the emitter, driver and gate decoder agree on the encoding.

**Audit long holds against the envelope.** For a falling pulse envelope with nonzero pace, estimate audible time as `start_volume × pace / 64` seconds, using the actual gain-scaled start volume. Compare with the programmed gate and note duration. Flag holds with more than 350 ms of potential silence. Inspect the source MIDI at those exact rows, including unused melodic stems. A dynamic-programming tracker can follow a harmonic long after the melody has moved. A single stem can also contain a chord. Confirm the phrase with note-offs, another stem and the take before replacing a hold. Keep this audit separate from the lead reference generated by the tracker.

In Quintra's Sun Golem, the original CH2 score held F5 for 146 rows from row 2044. Synth and Woodwinds both moved to C6, B♭5, G5, E♭5 and C5 at rows 2068, 2076, 2084, 2092 and 2108. Restoring the phrase also changes the bar energy, so recalibrate those bars after the note edit.

**Check vibrato in cents.** For pulse period `P = 2048 − register`, an upward excursion of `d` register steps bends by `1200 × log2(P / (P − d))` cents. A two-step bend at P=84 is about 42 cents. For a restrained delayed vibrato, try ±2 steps at P ≥ 176, ±1 at 88–175 and a straight tone below 88. Check the highest sustained note and the octave below it.

### 5.8 Check fast runs against the take

A high lead score can hide a lost arpeggio when the saved reference and arranger share a pitch tracker. Look for eight or more consecutive sixteenth-note attacks spanning at least three pitches in a melodic stem. Compare the strongest velocity layer with both pulse channels. Flag sustained notes, missing retriggers and jumps between loud and quiet channels for review. Check repeated figures separately.

1. Write down the pitches from the stem and check them against the full recording. A loud octave or fifth may be a harmonic. Check the preceding pickup and the return to the next chord.
2. Test local timing. At eight rows per beat a sixteenth lasts two rows, or `15 / BPM` seconds. Check nearby offsets against audible attacks. An export can be early in one phrase even when the downbeat is right. Keep the rest of the song aligned.
3. Try one pulse for the complete figure and sparse quieter support on the other. For six frames per note, audition a five-frame gate. Check the faster boss tempo for swallowed attacks. Preserve bass and drum timing, then recheck attack jumps over the full loop.
4. Compare full emulator captures against the same take. Keep the frozen reference and report any gate failures separately.

From this skill directory, with NumPy, SciPy and SoundFile installed, this example checks eight sixteenths at 150 BPM. Use the actual row-zero offset for an untrimmed take. Both renders should start at row zero.

```sh
python scripts/check_run.py take.wav previous.wav candidate.wav \
  --offset 0.536 --start 58.91 --step 0.1 --notes 59 66 71 75 66 71 75 78
```

The first line compares target amplitudes at nearby time shifts in note slots. For each render, the tool averages the target pitch amplitude relative to the strongest pitch in each slot and compares the full pitch spectrum with the take at the supplied start. Weak slots fall below half the strongest amplitude. This is a listening aid for MIDI 48–88. Bass, overtones and simultaneous voices can affect both measures. Verify attacks independently and listen at matched levels before committing a transcription.

**Shape a run after its pitches are right.** Compare the relative accents of individual notes and how far each note fades. The script filters the full mix to 340–3800 Hz, measures each slot’s level over its first 2–75% relative to the phrase mean, and compares late (60–85%) with early (15–50%) level in dB. A negative tail means the sound fades. MAE is the mean absolute difference from the take across slots. Check both the average fade and the individual errors. A good average can hide alternating gaps and long notes.

Check the alignment first, since a frame of offset can move an attack across a window boundary. Repeat the comparison at nearby plausible offsets. Look for gain steps across bar lines before reducing individual velocities. Try extending the crest of a run into the next attack while keeping the surrounding notes detached. Listen across the transition and check the faster version separately. The measurements include accompaniment and cannot identify lead velocity on their own.

For a repeated pattern, inspect the median pulse profile. The script divides each slot into 20 bins, takes the median level per bin across the run and reports its range and steepest rise. A rise at −20 ms means the largest increase occurred near the end of the preceding slot. Verify against the recording before moving any notes. When the profile is nearly flat, the reported rise is unreliable. Split the phrase wherever articulation changes.

For example, Frost Wyrm around 1:03 has a connected pickup followed by very short synth notes. With about six console frames per sixteenth, a one-row lead followed by one row of rest restored the gaps. A quieter supporting pulse through the gap kept the mix from dropping out completely. Compare with the original at both tempos before reusing that gate elsewhere.

### 5.9 Scan before asking for listening feedback

Run `python scripts/scan_runs.py soundtrack.json > review.json` on every new set of full-loop captures. The input is a JSON list. Use a distinct slug for each tempo. Times are in seconds. Set `offset` to the take's row zero, `delay` to the render's measured row zero, and `ratio` to render duration divided by normal duration. The defaults are 0, 0 and 1. Use the actual tempo and measure offsets independently.

```json
[{"slug":"example","take":"take.wav","render":"normal.wav","bpm":150,"offset":0.36},
 {"slug":"example_low","take":"take.wav","render":"fast.wav","bpm":150,"offset":0.36,"ratio":0.875}]
```

The scan searches overlapping groups of 16 sixteenths for changing upper pitches, allowing an octave shift. Inside each window it also looks for eight-note runs that collapse into one or two pitch changes. Check `motion_seconds` for the onset of a suspected hold. A loud bass or a quiet counterline can hide the pattern from a whole-bar comparison. Compare isolated synth and keyboard onsets against both pulse channels, even when the pitch is present lower in the mix. Preserve the contour on one pulse and simplify the support only where the moving line needs space. The scan groups neighboring flags and gives a priority timestamp per group. Review cases with both weak pitches and lost separation first. Use stems, note-offs and the focused check in §5.8 to confirm the octave, timing and articulation. Compare the same passages again after rendering. Check sudden attack jumps, long holds and loop boundaries separately. A drum or overtone can dominate a full mix. Sparse phrases, quiet inner voices and runs shorter than a window may escape detection. Zero candidates means no qualifying windows were found. Use `--fail-on-review` to return a nonzero exit status when review cues exist.

Before release run `python scripts/scan_runs.py candidate.json --baseline previous-scan.json --fail-on-new > release-review.json`. Generate the baseline from the previous audio with the same script, source takes, offsets, tempos and slug set. Keep each speed separate. This blocks new holds, missing tracks and shortened renders. Inspect `motion` for existing suspects even when the comparison passes. Always recheck reviewed phrases against the source. Do not refresh the baseline until those checks pass.

### 5.10 Verify the audio after the envelope decays

Compare the source mix, pitched stems and rendered audio across the entire loop. Cross-correlate each decoded audio stem against the mix near the start, middle and end. Record the lag with its sign. Mire Sovereign needed the synth sampled 64 ms earlier than the original mix and 76 ms earlier near the end. Measure each song individually. MIDI lead-in and decoded audio lag are separate quantities.

Capture the pulse channels in isolation at both gameplay speeds. On the Quintra render host use NR51 mask `0x21` and map each frame-log song row to the corresponding sample range. Compare the same score rows at normal and accelerated playback. An encoded hold can outlive the envelope or gate. Flag contiguous spans of at least 320 ms of score time where the combined pulses fall below −60 dBFS RMS and a melodic stem stays above both −44 dBFS and 11.25 dB below its 90th-percentile row level. Use these as review thresholds. Check bass-only breaks, tails and intentional rests by ear before adding notes. Repeat after changing bar gain.

Count reference attacks once per played onset, with pulse and bass coverage reported separately. Check the full mix in sections against the original, including fast alternating notes inside a longer transcribed hold. Report the denominator and frequency range for pitch comparisons. A dominant harmonic can win the pitch test even when a different note sounds right. Save an aligned A/B player and compare at equal perceived loudness before release.

### 5.11 Separate attack jumps from pitch errors

Measure each lead attack twice, in the isolated channel and in the complete mix. At 48 kHz use K-weighted mean-square level over 2.5–37.5 ms after the trigger and compare adjacent attacks. Check large jumps at bar boundaries against changes in duty, gain, soft flags and concurrent drum hits. Keep intentional accents. Smooth the score controls first and verify both speeds in the engine. Recheck previously reviewed onsets after changing ties or adding a turnaround. A zero-gain final bar can hide the entire new phrase.

For a suspect pitch compare the emitted code, the hardware period and the recorded fundamental. Check the period of a few intact cycles when a fast decay confuses the FFT. Separately check whether the score follows the source. Require agreement over the note duration between the full mix and an aligned melodic stem before moving a note by a semitone. Review octave doubles together. Treat harmony, slides and passing notes as musical decisions. Record timestamped changes and preserve a level-matched comparison.

### 5.12 Check for triplets and tempo drift

Measure recurring attack intervals in windows across the whole take before choosing a subdivision. For Hexa Dragmar’s second Last Testament take, the short pulse moved from about 105 to 100 ms. Strong accents recurred every three pulses. Confirm the accents with separated drums and check the phase against the synth. Forcing those notes to alternating positions on a straight sixteenth grid creates uneven gaps.

For a variable tempo score, store cumulative target times, derive the duration of each group and preserve fractional frame carry between groups. Time a partial first note separately. Verify both speeds by comparing each row and the initial rows after the loop against the score. If the song crosses banks, check the notes on both sides of the seam, then play through the handoff in the emulator. Keep the source and the two console recordings synchronized by song position in the comparison player.

### 5.13 Check groove and short answers before release

1. Align the drum and bass stems independently (§5.10). Compare the strongest kick, snare and hat onsets against the CH4 events and the rendered transients in every section. Count missed beats and measure signed offsets in subdivisions. Check empty drum bars against the stem. A perfect event match between IR and ROM can reproduce a transcription error. In Mire Sovereign the kick came two sixteenths late around 0:39 and the score dropped an earlier stretch of drums. Keep the backbeat when simultaneous hits compete for CH4.
2. Compare the bass roots, retriggers, rests and pickups against the bass stem. For an underpowered refrain, compare 50–200 Hz, 240–550 Hz and 550–1200 Hz in the source and old and new renders over the same bars. These ranges overlap the instruments' harmonics. Confirm with isolated channels. Try holding the lead through an apparent octave flicker and giving the lower answer to CH1. Recheck each reprise and the low-health version.
3. Supplement the longer run scan with sliding four-note windows on the fitted subdivision. Flag three or more distinct pitch classes with a change at each step in the original and fewer than three pulse attacks in the score. Check the aligned pitched stems, the duration of each peak, octave doubles and bass harmonics. Also check sustained upper tones while CH1 is free. Preserve strong existing parts and record confirmed additions as expected row and pitch pairs in the game's regression tests.
4. Measure isolated and combined attacks before and after edits. For the Quintra comparison, export a NumPy integer matrix with one row per driver step in CH2, CH1, CH3, CH4 order, including any banked coda. Supply the matching one-loop sbhost log, full mix and stereo pulse capture at the same speed. The frame log must start at song row 1 and end on the next row 1. Use the same timing for both captures and verify their alignment. Run once per speed and revision with NumPy and SoundFile installed.

   ```sh
   python scripts/check_attacks.py score.npy mix.frames.csv mix.mp3 pulses.wav > attacks.json
   ```

   This reproduces the unweighted 3–35 ms comparison. Keep it separate from the K-weighted listening check in §5.11. The report lists isolated attacks below −60 dBFS and adjacent attacks less than 350 ms apart with a change above 5 dB in either recording. Check the signed changes and the previous and current drum codes. A kick can move the whole mix by 5 dB while the lead stays level. For genuine jumps across occupied bars, try reducing the bar gain difference in small steps. Preserve intentional silence, accents and section changes. Compare the same passages after rendering again.

5. Report the number of attacks checked, remaining flags per song and timestamps for listening. Distinguish source coverage, correct playback of written notes and audibility in the complete mix. Verify the published comparison uses the selected take, including any remakes. Keep the earlier arrangement available and match musical position when switching speeds.

### 5.14 Sweep the full soundtrack for broken phrases and drum dropouts

Run this after §5.13, even if all individual note checks pass. Use NumPy, SciPy and SoundFile. Make one manifest entry for every boss or cue. Capture one entire loop for each version, with the same build, speed, boot frame, start and sample trim for all three recordings. Use an sbhost frame log as in §5.13. Verify the isolated captures have the same row transitions as the mix. For Quintra the masks are NR51 0x21 (left lead, right counter) and 0x48 (left bass, right kit). Confirm routing before interpreting silence.

Example manifest for one cue, with paths relative to the command's working directory.

```json
[{
  "slug": "boss",
  "score": "boss.npy",
  "take": "source.wav",
  "offset": 0.0,
  "drums": "drums.wav",
  "drum_offset": 0.0,
  "step": 2,
  "bar_slots": 16,
  "versions": {
    "normal": {"frames":"normal.csv", "mix":"normal.wav", "pulses":"p.wav", "rhythm":"r.wav"},
    "low": {"frames":"low.csv", "mix":"low.wav", "pulses":"p-low.wav", "rhythm":"r-low.wav"}
  }
}]
```

- Use the four-column integer score from §5.13. A slot spans `step` driver rows. For Hexa's triplets use one row per slot and 12 slots per bar. Always include normal speed. Include every gameplay variant under a unique key. Check the input list against the expected catalog before saving a baseline.
- Both offsets are absolute seconds into their respective files at normal row zero. A positive drum offset samples later in the stem. Estimate the difference by cross-correlating several separated sections against the take. Use the median only for stable alignment. For drift, align the stem to the score clock first. Avoid peak matches displaced by a whole beat. Use the chosen remake for every stem.
- Strongly prefer adding `"stem":"melodic.npy"` to each entry. Supply a nonnegative matrix with one row per score row and columns indexed by MIDI pitch 0–91 or higher. Sample the aligned melodic stems over each subdivision, taking the maximum linear spectral amplitude at each pitch across synth, keys, guitar and brass. Without this optional file, bass overtones in the full mix can look like a missing melody. Check any flagged rest against isolated stems.
- The scanner compares 8, 16 and 32 slots, samples the mix on each version's actual clock, and allows ±4 slots in the source for harmonic matching. Inspect large offsets separately. It flags a weak match in both pitch-class content and timing, sustained pulse loss under active melody, and excess register jumps. Adjacent windows overlap. Group related flags by time, retain both speed timestamps, then switch between the original and capture with a few seconds of lead-in. Avoid counting overlapping windows as distinct errors.
- For CH4 compare three things separately. Check the stem during score gaps of at least 500 ms, distinguish total rests from missing kick/snare under other kit pieces, and measure the isolated channel after each written hit. The detector excludes the first 100 ms and final 60 ms of each rest. It flags a stem above 65% of its 90th-percentile envelope for over 10% of the interior. A `quiet_hit` is below −60 dBFS for the row. Decay from a previous hit can hide a missed trigger. Confirm ambiguous cases with register writes. For audible hits buried under pulses compare relative levels and beat accents before raising the whole kit. Check transitions, deliberate breaks and truncated source tails manually.

```sh
python scripts/scan_cohesion.py songs.json > before.json
# Re-render and update the recording paths in songs.json.
python scripts/scan_cohesion.py songs.json --baseline before.json --fail-on-new > after.json
python scripts/pick_highlights.py songs.json > highlights.json
```

The baseline compares exact row intervals, flag type and speed. A missing track or changed version list, score length, subdivision or stem coverage invalidates comparison. Recheck the mix whenever an interval moves or a note is restored. A clean comparison can still contain existing flags.

For a listening page, audition the top candidates per song. The arpeggio score rewards fast figures spanning three to five pitch classes. The hook score rewards a repeated contour, a clear lead and varied note lengths. Skip weak matches. Cut at musical boundaries, keeping the selected phrase aligned in Suno, GBC and low-health audio. Test continuous playback, source switching and jumping back to the same position in the full track.

### 5.15 Expressive v5: pulse micro-phrasing, 30 Hz chord arps, drum fills and the hardware gate

Expressive v5 builds on v4 (audio-guided sustain recovery, per-note `row_expr` velocity, slew-limited bar gains, multi-stem CH1 flavor; see the upstream arranger rules in §4). It adds three driver-backed expression layers on Quintra GBC song mode. Reference implementation: [`scripts/suno_chip_v5_arranger.py`](../../scripts/suno_chip_v5_arranger.py) (arranger) and [`patches/quintra_v5_driver.patch`](../../patches/quintra_v5_driver.patch) (driver + emitter). Historical demo and reproduction steps: [`docs/HANDOFF-ASTRA.md`](../../docs/HANDOFF-ASTRA.md). Listen: <https://struktured-labs.github.io/quintra-sound-test/v5-ab/>.

**Check the destination before arranging.** Inventory the track IDs, source takes, loop lengths, row times and protected passages. The ten-track demo omits Blood Hydra and uses the short Hexa recording. The current score includes ten bosses and Riftwild Den. Hexa uses take 2 with 1,956 triplet rows, a variable clock and a separate coda. Preserve these and all reviewed melody and counter runs. Leave native stage compositions out of the Suno converter.

- For an unedited straight-grid IR, use the arranger with an explicit `--all` or `--tracks` list. Supply `--config catalog.json` with the fields in `ALL_TRACKS` for a different inventory. Check the output manifest against the requested list. Emit into an isolated build. Only use `--replace-catalog` when intentionally discarding the omitted songs there.
- For an already reviewed score use [scored_expression.py](../../scripts/scored_expression.py). Feed `expression(rows, strengths, times, protected, rows_per_bar, lead_volume)` the existing four-byte rows, aligned amplitudes per MIDI pitch, the exact row boundaries in seconds (include the loop end), protected row indices, bar length and CH2 start volume. Merge the three returned arrays into the matching score. Preserve soft-note flags and compare all three pitched lanes byte for byte. Add percussion only in confirmed gaps. Diff the rendered versions against the previous capture with §5.14.
- Normalize MIDI bytes to 0–1 once, match velocities by onset **and pitch**, and limit adjacent jumps after applying the driver’s soft-note attenuation. Require both stem energy and continuing pitch for automatic sustain recovery. Check muted or detached long notes even when the next note is contiguous.
- Check *existing* holds as well as extensions. A zero-pace envelope can make an old tracking error much louder. Require continuing pitch evidence through the second half of a hold. If the stem moves, retain the original decay. Intersect new harmony warnings with held rows and compare the isolated lead to the stem before accepting a render. A clean onset check can miss a masked answering phrase.
- Compare adjacent attacks in the rendered pulse audio. If they jump by more than 5 dB within 350 ms, check duty flicks even when adjacent volume bytes are identical. Remove the implicated ornament and retest both speeds. Verify the assembled driver after a bank repack, because repacking can change object timestamps.
- Test the emitter with a truncated array, invalid FX bits and a partial manifest. Each must fail before writing. Test the arpeggio through an SFX interruption and a chord change on a hold. Rebuild and check both ordinary and low-health playback including the loop.

All three layers are optional pointers on `music_song_t` (`row_expr`, `bar_arp`, `row_fx`). A song whose pointers are 0 plays exactly as before, so the patch is backwards compatible with every existing song.

- **Pulse micro-phrasing: 2-bit-per-row `row_fx` on CH2.** Four rows are packed per byte, 2 bits each.
  - **Bit 0, duty attack flick.** On an accented or phrase-start lead attack, start the note at 12.5% duty (`NR21 = 0x00`) for 2 frames, then restore the bar's sustain duty (25% or 50%). The thin, bright attack gives the note a pick-like bite without changing its body. Skip it when the bar duty is already 12.5%.
  - **Bit 1, pitch scoop.** On an expressive held phrase entry, start the note 2 semitones below the target, step to 1 semitone below after 1 frame, and land on the exact target after 2 frames. Only apply it when the target is at least 2 semitones above the pulse floor.
  - Both timers are cancelled by the next CH2 attack, rest or cut, so a flick or scoop never bleeds into the following note. Keep them on accented and phrase-entry notes only; on every 16th they turn into a slur.
- **Authentic 30 Hz CH1 3-note chord arpeggios (`bar_arp`).** One byte per bar: low nibble `iv1`, high nibble `iv2`, both in semitones above the CH1 note; 0 means off.
  - When expression is present only CH1 attacks carrying the sustain bit can start the arp. The driver cycles root → root+`iv1` → root+`iv2` on CH1, changing pitch every 2 frames (about 30 Hz), and only while SFX leave CH1 free. Tones above the pulse ceiling fold down an octave. Articulated (plucked counter-line) CH1 notes are not arpeggiated.
  - The arranger picks the dominant 3-note chord per bar from Suno's polyphonic harmony stems (min, maj, min7, dom7, maj7, sus4, sus2, dim, aug, power) and turns `bar_arp` on only for genuinely chordal, sustained bars. Bars with an active melodic counter-line keep that line.
  - This is how Game Boy Legends imply chords on one pulse (*Mega Man V* 16th arp, §5.1). Because the arp runs at frame rate it costs no rows, leaves CH2 alone, and stays under the lead: CH2 − CH1 measured +6.5 to +8.7 dB across the 10 v5 tracks.
- **Expressive CH4 drum groove and fills** (from the Suno Drums MIDI, on top of the `#1459`/`#1503` kit):
  - **Ghost snares (`snare_ghost`):** soft off-beat 16th snares. Syncopated off-beat snares that are not the backbeat become ghosts, and quiet ghosts are added on off-beat 16ths in grooves that have none, never on a row that already holds a kick, snare, clap, tom or crash.
  - **Descending pitched tom fills (`tom_hi` → `tom_mid` → `tom_lo`):** on the last beat of every 4th bar when the Drums MIDI shows toms, percussion or snare-fill activity there (at least 2 candidate rows). Up to 3 hits, and kicks on those rows are kept.
  - **Cymbal crashes (`crash`):** on section downbeats (bar 0, 8-bar entries, energy lifts with a crash/cymbal in the MIDI). On a true section-downbeat crash, CH4 plays the crash and CH3 supplies the downbeat low end.
  - The patch adds `snare_ghost` and `hat_ghost` to the drum class map and priority list. Every added hit stays on the 16th grid: all 10 v5 tracks measured **0 unintended off-grid attacks**.
- **Bass `wave_level` calibration (NR32).** `wave_level` 32 (0x20) = NR32 100%, 64 (0x40) = NR32 50%. Start at 32 and reduce the bass to half volume with 64 on any track where the isolated-channel check shows **CH2 − CH3 < +3.0 dB**. In the historical demo, Crystal Colossus, Briar Crown, Shadow Reaper, Hexa-Dragmar and Riftwild Secret Dungeon use 32; Kilnback, Frost Wyrm, Mire Sovereign, Sun Golem and Void Lord use 64. The tightest margins were Shadow Reaper (+3.67 dB) and Briar Crown (+4.00 dB), so recheck them after any bass or lead edit.
- **Mandatory v5 hardware gate (SameBoy 16-bit + PyBoy APU audit).** Run every track through all of these before publishing:
  - [ ] SameBoy 16-bit render (`sbhost`) for the mix and each isolated channel (NR51 `0x11`/`0x22`/`0x44`/`0x88`), resampled to 48 kHz with a 20 Hz DC block.
  - [ ] **0** CH1/CH2 DAC-off pops and **0** SFX calls (PyBoy frame audit).
  - [ ] **0** clipped samples and **|dc| < 1e-4**.
  - [ ] **0** unintended off-grid attacks. Preserve approved 32nds, pickups and triplets on the take’s own clock.
  - [ ] Review additional CH1 hits against aligned melodic onsets and the gaps in CH2 at each speed (§5.16).
  - [ ] Review phrase dynamics, harshness, melody coverage and CH1 availability, then compare arbitration under combat (§5.17).
  - [ ] **0** dead-air holds on CH2 and in the mix (§5.7 audible-time audit).
  - [ ] **CH2 − CH3 ≥ +3.0 dB** on isolated-channel RMS.
  - [ ] Register-level confirmation that the CH1 30 Hz arp steps, CH2 duty flicks and CH2 pitch scoops actually fire.
  - [ ] A/B listening MP3s loudness-matched (−19 LUFS, −1.5 dBTP ceiling) and aligned to row 0 (§5.7), published append-only, then checked for HTTP 200 and MD5.

### 5.16 Check for extra high notes in the gaps of a fast lead

Run [scan_counter.py](scripts/scan_counter.py) after the final render and before publishing. A spectral peak can be the tail of an earlier note. A new attack on CH1 makes it sound like a duet. This is especially conspicuous when CH2 leaves a 50 ms gap. Check the *start* of the source note separately from its duration and level.

Use the §5.14 manifest with an aligned `take`, `score`, and `versions.normal` plus each other speed. Each version needs its own `frames` and `pulses` (stereo CH2 left, CH1 right). Mark time zero using the source excerpt that starts on score row zero, or give `offset` in seconds into the take. Add `melodic_midi`, a list of paths to the matching synth, keys, guitar, strings and other pitched exports for that **specific take**. Omit drum, bass and duplicate MIDI exports. Omit the field when no matching export exists.

```sh
# From the skill directory, with numpy, scipy, soundfile and mido installed
python scripts/scan_counter.py songs.json > candidate.json
python scripts/scan_counter.py songs.json --baseline reviewed.json --fail-on-new > regression.json
```

- The scanner decodes staccato and soft pulse notes, follows recorded row changes and compares short CH1 attacks within seven semitones of the recent lead. It focuses on MIDI 60 and up, ≤165 ms and four or more lead attacks within ±360 ms. Octave reinforcement, unisons and repeated simultaneous pedal tones are outside this check. Continue to audit long releases, CH1 chord cycling and SFX handoffs separately.
- Fit the MIDI clock using CH2 alone. A whole-song lag can be one or two sixteenths wrong inside a run. Use local anchors within ±1.6 s and reject weak or repetitive fits. A matching pitch in another melodic stem can justify the attack. Uncertain fits and missing exports are `audio_only`. Review `outside_source` rows separately. The score may have a padded final bar.
- Supply the §5.14 `stem` strength matrix to spot octave folds. `stem_db` gives the pitch and strongest neighboring octave relative to the strongest MIDI 48–91 bin. `source_db` gives early and late pitch readings in the take. On a short row these windows overlap. `nearest_ms` is the distance to the nearest same-pitch attack when the local MIDI fit is credible.
- Triage `check_capture` first for absent or very quiet recorded pitches. Then compare `listen_first` with the take. Keep `review` and `context` for the wider pass, especially phrases where octave transfer, repeated pedals or multiple instruments can explain a hit. These tiers are listening priorities, never counts of wrong notes.
- Review `in_rest` first, then `between` attacks that run across a change, and `together` attacks that replay a recent lead note. Inspect the isolated pitch and volume at **both speeds**, the source onset, early/late amplitude and neighboring phrases. Listen to repeated patterns for an independent answering voice. Never auto-delete a hit because MIDI is incomplete or the rendered pitch is bright. Never treat an old onset lock as proof of intent.
- In Frost Wyrm the lead goes E5 → C♯5 → G5. A faint E5 still in the mix beneath G5 induced an extra CH1 attack at row 1164. The approved Solo-G version rests CH1 there. Keep a reviewed rest (0) distinct from a hold (1), which keeps the underlying harmony. Clear orphaned holds through the next event. Preserve the lead, bass, percussion and phrasing. Compare against the release using the same driver and gain.
- Before trying an edit, check the score immediately before the repair pass. Restore an interrupted note with a hold only if the current preceding note is still the right one. A pulse at G♯3 has a third harmonic near D♯5. That peak may remain when a D♯5 trigger is removed. Check the underlying command, the fundamental and the release instead of suppressing the entire harmony. Re-render both speeds. A CH1-only edit should leave the isolated CH2 recording sample-identical with the same driver and clock.
- Listen and record a decision for each questionable phrase. Protect the actual rest or hold commands as well as accepted attacks. For example, set `"counter_gaps": [[1164, 0], [1165, 0]]` on the revised Frost entry. These exact byte checks run before heuristics, even without a baseline. Only promote a reviewed report to baseline after checking the inventory, coverage and time alignment. The comparison checks changed attacks by row and pitches. Recheck changed envelopes, levels and timing separately.

### 5.17 Check average attack level, brightness and missing voices during play

Run [scan_phrases.py](scripts/scan_phrases.py) alongside §§5.14–16. Use the same manifest, including the aligned melodic `stem` matrix, `take`, optional `offset`, `score`, protected `counter_gaps` and each version's `mix`, `frames` and `pulses`. Require both normal and low HP for Quintra. Use matching clean recordings with no effects. Run from the directory that the manifest paths resolve against.

```sh
python "$skill/scripts/scan_phrases.py" songs.json > clean.json
```

- Start with flags that repeat at both speeds near the same score row. Compare the previous and following phrases at matched playback gain. Times are seconds on each recording's own clock. Add the take offset to the normal time for the source. Row ranges exclude the end. Check `compared_rows` for padded tails and listen across the loop seam separately.
- **Dynamics.** Compare ~0.8 s on each side of each row. A pulse step requires at least three attacks each side, a ≥3 dB median and ≥2.5 dB same-direction mean change in 3–35 ms RMS levels. A mix step requires ≥3 dB in time-weighted power. Both must exceed the signed source change by ≥2.5 dB in the direction of the jump. Check the stems too, since full-mix level can hide an instrument's intentional accent. The local maxima are triage points. Their exact boundaries may move.
- **Read the controls.** Compare attack counts, soft commands, pre-attenuation expression volume, bar gain and duty codes (0–3 map to 12.5%, 25%, 50%, 75%). At Mire Sovereign row 2305 in music12 the median counter volume stayed at 9 while soft commands went from 1/3 to 5/5, gain fell and duty narrowed. Attacks dropped 8 dB. Test one change at a time, starting with stacked attenuation. When the previous window has zero attacks, inspect the held note's decay and the returning drums before touching velocity. Keep deliberate accents and quiet breaks.
- **Brightness.** Check sustained 2.5–6 kHz power relative to total power in the isolated pulses and mix together. Flags need >−8 dB in the pulses, >−11 dB in the mix and >−8 dB in at least 60% of the pulse rows. Compare source share, duty, register and duration. A bright solo can be intentional. Use §5.14 for excess motion and conflicting lines. Check the noise channel separately before changing drums.
- **Melody.** Flag ~650 ms spans where a strong pitch in both take and melodic separation has little recorded pulse support for ≥60% of the time. Allow octave changes and one row either side. Exclude likely bass octaves and thirds of the harmonic series. A high `written_fraction` means the pitch class already appears in the pulse commands. Check decay and masking first. Verify local alignment, harmonics and independent onsets with §5.16 before calling a note missing. These are acoustic clues, never proof of transcription errors.
- **Accompaniment.** A short rest can be important phrasing. Check for at least three rows and 140 ms of CH1 rest at every speed, below −52 dBFS, with no protected gaps, audible lead and evidence for both voices in the source. Exclude nearby clashes and obvious harmonics. `counter_review` identifies a listening window only. Never fill it automatically. Preserve existing holds and rests. Without combat traces, availability during play is unknown.

#### Test the same score with combat effects

Quintra uses CH2 for lead, CH1 for harmony, CH3 for bass and CH4 for drums. Weapon and enemy effects can claim CH1 and CH4. A missed trigger or interrupted arp can leave a long hole through subsequent holds. Keep these traces separate from the zero-SFX render checks.

For the Quintra beta132 layout, use a clean matching ROM, generated headers, linker `.noi`, assembler `obj/src/audio/sfx.sym` and `music_fx.lst`, plus PyBoy and the game's test dependencies. Set `skill`, `game` and `traces` to absolute directories. Verify the ROM hash against the release. Review the hooks and fixture offsets against the game source whenever the build changes.

```sh
(
  set -e
  cd "$game"
  export PYTHONPATH="$PWD/scripts/quintra_sitecustomize:$PWD/scripts"
  for stage in 0 1 2 3 4 5 6 7 8 9; do
    python "$skill/scripts/trace_quintra.py" "$traces" --stage "$stage"
  done
)
python "$skill/scripts/scan_phrases.py" songs.json --traces "$traces" > candidate.json
python "$skill/scripts/scan_phrases.py" songs.json --traces "$traces" \
  --baseline reviewed.json --fail-on-new > regression.json
```

[trace_quintra.py](scripts/trace_quintra.py) uses the game's boss entry fixtures, fixed player HP and ward, and keeps stage 9's boss alive for a complete loop. Test idle and held A at normal and low HP. Each route begins after the requested HP layer latches. [combat_rows.py](scripts/combat_rows.py) checks the exact four score bytes at every row, controls across conditions, CH1 attack writes and drum dispatches against the busy timers. Reject incomplete routes. Increase `--frames` for longer loops. A channel is excluded from opportunity checks if busy at any sampled row start. Between-row steals, shortened tails and masking still require playback review. Test movement, different weapons and late phases separately.

Compare skipped rows by channel and route. A higher total number of played hits can hide lost downbeats elsewhere. Check both `added_losses` and `recovered`. Keep any experimental ROM and its results separate. Never shorten critical warning or reward cues on the basis of a clean recording. Promote a baseline only after review. The gate reports new locations, changed step size (≥1.5 dB), stronger pulse brightness (≥1.5 dB), increased uncovered fraction (≥0.15) and new skipped rows. Recheck changed source alignment and score revisions explicitly.

## 6. Reuse checklist
1. Refresh Suno JWT silently (`refresh_suno_cookie_if_stale()`). Check `/api/billing/info/` quota.
2. Extract stems + per-stem `.mid` for chosen takes using `SUNO_HEADED=1 xvfb-run -a --server-args="-screen 0 1600x1000x24"` + `stems_driver.py` (under `MemoryMax=6G`), or use the Demucs Melody v3 fallback if conserving downloads.
3. Compensate MP3 lead-in (`+31.5 ms` on Suno MIDI), fit the subdivision and cumulative frame timing (§5.12), and run pedal-aware DP lead extraction (`melody.py`) for CH2 + section-appropriate CH1 role (arpeggio / 8-frame echo / doubling / parallel / pedal / rests) + volume-pulsed or octave/oom-pah CH3 wave bass + CH4 drum kit.
4. Apply the upstream arranger rules in §4: recover sustained note-offs from aligned stem RMS (§5.10), map per-note velocity + local RMS into pulse volume and articulation, and assign CH1 per bar to the highest-salience non-lead flavor stem.
5. Apply the GB Legends Playbook hooks: duty-cycle contrast & section-boundary swap, shaped envelopes (no flat sustain), CH3 volume motion, and boundary-only drum fills.
6. Calibrate per-song loudness/dynamics (`calibrate_briar.py` pattern — calibrate only the target song without mutating other songs' calibration files).
7. Run the `#1528` per-bar gate + per-channel RMS verification (`CH2 − CH3 ≥ +3 dB`, lead leaps ≥5th < 15% Demucs / < 8% Suno MIDI, stolen lower drops < 5%, drums F1 ≥ 0.99).
8. **Render listening MP3s through SameBoy 16-bit** (`~/projects/quintra-artifacts/suno-chip/briar-suno-midi/sameboy-ab/sbhost`, never PyBoy 8-bit), Normal + LOW HP / frantic. Run the aligned listening and source checks in §§5.7–5.14 before promoting into the ROM. For an authorized listening-page release, append the new version and verify HTTP 200 + MD5 match.

## 7. Render & quality checklist
- [ ] Hook is iconic within the first 4–8 bars and sits clearly upfront (**CH2 − CH3 ≥ +3 dB**).
- [ ] Opens strong and escalates to an intense high (`#1568` bar dynamics); never peters out before the loop.
- [ ] Sustained synth/brass/guitar/string notes follow the aligned stem RMS tail (§4 upstream arranger rules, §5.10 lag), and long holds (>2 beats) keep a slower decay or held/swell envelope so the audible gate matches the programmed duration.
- [ ] Per-note pulse volume (`NR12`/`NR22`) and articulation follow MIDI velocity + local stem RMS; bar-boundary gain jumps stay ≤ 5 dB.
- [ ] CH1 carries the highest-salience non-lead flavor stem in each section (counter-melody, signature arp, answer, or chordal motion), separated from CH2 by duty, register and volume.
- [ ] Check attacks against the fitted straight, swung or triplet grid across the entire loop and review unintended flams.
- [ ] Published listening MP3s rendered via **SameBoy 16-bit** (not PyBoy 2.7.0 8-bit, which injects 60 Hz zero-sample clicks + 8-bit hiss).
- [ ] Renders are **music only, no SFX**. For a dedicated music-only ROM verify the render entry point omits gameplay and SFX. For a gameplay capture, exercise a known cue and verify a nonzero suppressed count with zero audible SFX.
- [ ] Zero clipped samples and near-zero DC offset (`|dc| < 1e-3`).
- [ ] Every channel in range and monophonic; no stuck notes; clean loop seam.
- [ ] Hook checked against well-known themes.
- [ ] Raw takes, prompt, generation count, and Suno credits/downloads spent logged in `meta.json` in the persistent artifacts dir.
- [ ] Expressive v5 songs pass the §5.15 hardware gate: 0 CH1/CH2 DAC pops, 0 SFX, 0 clipped samples, `|dc| < 1e-4`, 0 unintended off-grid attacks, 0 dead-air holds, and **CH2 − CH3 ≥ +3.0 dB** (calibrate bass `wave_level` 32 → 64 if needed).
