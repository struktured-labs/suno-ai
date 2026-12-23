# Handoff to Astra: retro chip music R&D after Expressive v5 (Quintra GBC)

Written December 23, 2026 (ET) by the Retro Chip Music lane, at Carmelo's request, so Astra can take over Suno-to-retro-console chiptune R&D from the verified Expressive v5 GBC 10-track rollout.

Start with the skill: [`skills/suno-retro-chip-music/SKILL.md`](../skills/suno-retro-chip-music/SKILL.md). The v5 rules are in **§5.15**, which builds on §4 (Expressive v3 + upstream arranger rules) and §§5.7–5.14 (listening and verification passes).

## Review corrections

The table and checksums below belong to the original ten-track demo at `9853469`. The revised arranger changes the rendered audio. Recheck every export. The demo omits Blood Hydra and uses a 64-second Hexa take. Never overwrite the 1,956-row Last Testament, including its coda, with that take. For the current eleven scores follow the preservation steps in §5.15 first.

NR32 takes a hardware code. Change 32 to 64 to reduce bass. Velocity bytes such as 90 need division by 127 before combining with normalized strengths. A strong simultaneous chord tone must never supply the lead velocity. Validate every requested alias and all table lengths before emitting. A partial manifest used to erase unrelated songs.

## 1. What shipped in Expressive v5

Three pieces, all verified on the 10 Quintra GBC tracks listed in §3.

1. **Driver extensions** ([`patches/quintra_v5_driver.patch`](../patches/quintra_v5_driver.patch), 6 files). Backwards compatible: every new table is an optional pointer on `music_song_t`, and a 0 pointer means legacy behavior.
   - `src/audio/music_song.h`, `music_song.c`, `music.c`: add `row_expr` (v4 per-row velocity/sustain byte), `bar_arp` (v5 per-bar CH1 chord intervals) and `row_fx` (v5 2-bit-per-row CH2 micro-phrasing), and load them when a song starts.
   - `src/audio/music_fx.c`: CH2 2-frame 12.5% duty attack flick and 2-frame pitch scoop (−2 → −1 → target semitones); CH1 30 Hz 3-note chord arpeggio (pitch step every 2 frames, only while SFX leave CH1 free, octave fold above the pulse ceiling, skipped on articulated counter notes); v4 per-note lead/counter volume and long-sustain hold (pace 0 + delayed vibrato).
   - `scripts/song_emit_quintra.py`: emits `song_<slug>_exprs`, `song_<slug>_arps` and `song_<slug>_fxs` arrays (row_fx packed 4 rows per byte), counts them toward the bank budget, and writes the three pointers into the song header.
   - `retro_chip_music/retro_chip_music/profiles/gbc.py`: adds `snare_ghost` and `hat_ghost` drum classes and their CH4 priority.
   - Apply this revision in a clean Quintra worktree at `cfcc1db12`. The original demo worktree already contains the earlier patch. Keep that build intact. Only generated data from an explicitly selected manifest belongs in a new build.
2. **Expressive v5 arranger** ([`scripts/suno_chip_v5_arranger.py`](../scripts/suno_chip_v5_arranger.py)). Reads the v3 IR + calibration, Suno per-stem MIDI and aligned stems, and writes v5 IR (`row_expr`, `bar_arp`, `row_fx`, new CH4 classes), calibration, `manifest-v5.json` and `v5_arrange_stats.json`. It keeps the v4 sustain recovery, per-note velocity and CH1 flavor allocation, and adds:
   - CH2 duty flicks and pitch scoops on accented and phrase-entry lead notes;
   - per-bar CH1 30 Hz chord arps on chordal, sustained bars (dominant chord chosen from the polyphonic harmony stems);
   - CH4 ghost snares, descending tom fills at 4-bar boundaries, and section-downbeat crashes;
   - per-track bass `wave_level` (32 = NR32 100%, 64 = NR32 50%) written into the manifest.
3. **10-track Quintra GBC rollout**: Crystal Colossus, Briar Crown, Kilnback, Frost Wyrm, Mire Sovereign, Shadow Reaper, Sun Golem, Void Lord, Hexa-Dragmar, Riftwild Secret Dungeon. All 10 pass the §5.15 hardware gate.

## 2. Listening page

- **Expressive v5 A/B player:** <https://struktured-labs.github.io/quintra-sound-test/v5-ab/> (sound-test repo commit `2750801d84966c9c36d7937f21a98772e7402e5c`).
- All 10 tracks verified HTTP 200, MD5 match, and 0 errors in headless Chromium.
- Mire Sovereign, Sun Golem and Void Lord have a 4-way comparison: **A** Suno original, **B** Expressive v3, **C** Expressive v5, **D** Expressive v4. The other 7 have A/B/C.
- Each track has timestamped "jump to" markers for a 30 Hz arp, a scoop + flick, a drum fill or the ghost groove.
- Page builder on blackmage: `~/projects/quintra-artifacts/suno-chip/v5-expressive/build_v5_ab_page.py`; site checkout `v5-expressive/quintra-sound-test/`.

## 3. Verified metrics (all 10 tracks, SameBoy 16-bit + PyBoy APU audit)

Source: [`docs/v5_full_report.json`](v5_full_report.json) (MD5 `86c97df651c7360dd0906cf62e569681`). "v5 MP3 MD5" is the loudness-matched C (v5) file on the A/B page.

| Track | Bars | Length (s) | wave_level | CH2−CH3 (dB) | CH2−CH1 (dB) | Peak (dBFS) | DC | Clipped | DAC pops CH1/CH2 | SFX | Odd-32nd flams | Dead-air CH2/mix | CH2 flicks/scoops | CH1 arp bars | CH4 ghost/tom/crash | A/B | v5 MP3 MD5 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Crystal Colossus (Boss 1) | 71 | 109.0 | 32 | +8.42 | +7.06 | -7.40 | -1.6e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 115/67 | 30 | 38/19/9 | A/B/C | `85b4fddb6366d8022677c4b2c797a977` |
| Briar Crown (Boss 2) | 49 | 71.2 | 32 | +4.00 | +7.76 | -5.71 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 114/52 | 14 | 22/21/7 | A/B/C | `2038b954fb355a0eb88d5f68af58a501` |
| Kilnback (Boss 3) | 33 | 51.7 | 64 | +7.03 | +8.23 | -8.73 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 37/28 | 14 | 16/16/5 | A/B/C | `1b130458ff0016d7e3720771a0f8121e` |
| Frost Wyrm (Boss 4) | 69 | 110.4 | 64 | +8.59 | +7.14 | -6.01 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 171/39 | 24 | 34/16/8 | A/B/C | `aaf6d5f014b0d9f8436f02ee250efb3c` |
| Mire Sovereign (Boss 5) | 85 | 137.0 | 64 | +8.76 | +8.68 | -7.91 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 87/66 | 50 | 18/10/11 | A/B/C/D | `09ade71df5600879dc77ba6a5fa70ef6` |
| Shadow Reaper (Boss 6) | 81 | 129.6 | 32 | +3.67 | +8.11 | -4.71 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 186/73 | 23 | 81/7/11 | A/B/C | `6dfebacc9b0d9f6e83eaec5b5588db75` |
| Sun Golem (Boss 7) | 93 | 139.6 | 64 | +9.12 | +8.37 | -7.54 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 121/56 | 38 | 79/29/12 | A/B/C/D | `8ed1d0975e42b7bfb372a8d89f28dc59` |
| Void Lord (Boss 9) | 77 | 123.2 | 64 | +9.81 | +8.74 | -7.12 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 150/58 | 30 | 49/19/10 | A/B/C/D | `1e5d2a5d128a7d46e3ac39d6962a9ba6` |
| Hexa-Dragmar (Boss 10) | 50 | 64.0 | 32 | +7.87 | +6.53 | -7.08 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 110/45 | 14 | 13/3/7 | A/B/C | `1d7dc9a8ba3b59c64a3cd5f313f82a6d` |
| Riftwild Secret Dungeon | 66 | 122.7 | 32 | +8.65 | +7.11 | -7.13 | -1.5e-05 | 0 | 0/0 | 0 | 0 | 0/0 | 150/65 | 15 | 6/5/9 | A/B/C | `92efe5a3fa26cb7b0c5d1ac8e2f93e0a` |

Every track: 0 DAC pops, 0 SFX, 0 clipped samples, |dc| ≈ 1.5e-5, 0 odd-32nd flams, 0 dead-air holds, and CH2 − CH3 ≥ +3.0 dB. The narrowest lead-over-bass margins are Shadow Reaper (+3.67 dB) and Briar Crown (+4.00 dB).

## 4. Where things live on blackmage

Host: `struktured@blackmage` (Tailscale `100.120.23.124`). Use persistent dirs only, never `/tmp`. Do not touch `konsolai-*` or `cowir-*` processes or audio.

| Path | Contents |
|---|---|
| `~/projects/quintra-artifacts/suno-chip/v5-expressive/` | v5 working dir: `arrange_v5.py`, `render_and_audit_v5.py`, `build_v5_ab_page.py`, `manifest-v5.json`, `v5_arrange_stats.json` |
| `…/v5-expressive/export/` | `suno_chip_v5_arranger.py`, `quintra_v5_driver.patch`, `v5_full_report.json` (the files packaged in this PR) |
| `…/v5-expressive/ir/`, `lanes/` | v5 IR + calibration per track; emitted lane JSON |
| `…/v5-expressive/rom-build/` | Quintra worktree with the v5 driver applied; music-only ROM `rom/music-render/quintra.gbc` (+ `.noi` symbols) |
| `…/v5-expressive/audio/`, `ab-audio/`, `sameboy-diag/` | SameBoy 16-bit v5 WAV/MP3; loudness-matched A/B/C(/D) MP3s; per-channel isolated renders and frame logs |
| `…/v5-expressive/quintra-sound-test/` | checkout of the sound-test Pages site (`v5-ab/`) |
| `~/projects/quintra-artifacts/suno-chip/suno-midi/` | Suno per-stem MIDI + stem MP3s per track (`01-crystal-colossus/` … `riftwild-secret-dungeon/`) |
| `~/projects/quintra-artifacts/suno-chip/briar-suno-midi/` | Briar Crown Suno stems/MIDI; `render/` v3 Briar IR; `sameboy-ab/sbhost` SameBoy 16-bit renderer (+ `sameboy_libretro.so` core) |
| `~/projects/quintra-artifacts/suno-chip/best-gbc/` | v3 baseline IRs, calibrations and refs for the other tracks |
| `~/projects/quintra-artifacts/suno-chip/v4-ab/` | Expressive v4 arranger, renders and audit scripts (D tracks) |
| `~/projects/quintra-artifacts/suno-chip/originals/` | Suno original takes (WAV/MP3) |
| `~/projects/quintra-artifacts/suno-chip/gb-legends/` | GB Legends APU traces and `gb-legends-playbook.md` |

## 5. Reproducing a v5 build and render

Run heavy Python/emulator jobs under `systemd-run --user --scope -p MemoryMax=6G`.

```bash
repo=$(git rev-parse --show-toplevel)  # run from the reviewed suno-ai checkout
out=$(mktemp -d)
git -C ~/projects/penta-dragon-remake worktree add --detach "$out/rom-build" cfcc1db12
cd "$out"

# 1. Apply the driver to the fresh base
patch="$repo/patches/quintra_v5_driver.patch"
git -C rom-build apply --check "$patch" && git -C rom-build apply "$patch"

# 2. Arrange: Suno per-stem MIDI + v3 IR -> v5 IR, calibration, manifest, stats
systemd-run --user --scope -p MemoryMax=6G python3 "$repo/scripts/suno_chip_v5_arranger.py" --all --out-dir "$out/ir" --manifest-out "$out/manifest-v5.json" --stats-out "$out/v5_arrange_stats.json"
#    or a subset:  python3 "$repo/scripts/suno_chip_v5_arranger.py" --tracks mire_sovereign sun_golem void_lord
#    outputs: ir/<slug>.ir.json, ir/<slug>.cal.json, manifest-v5.json, v5_arrange_stats.json

# 3. Emit song data into the worktree and build the music-only ROM
cd rom-build
# This historic demo intentionally excludes Blood Hydra. Use a disposable build only.
python3 scripts/song_emit_quintra.py ../manifest-v5.json --replace-catalog --out ../lanes   # writes src/audio/songs/song_<slug>.c + song_index.h, lanes JSON to --out
make music-render                                                          # -> rom/music-render/quintra.gbc
cd ..

# 4. The external demo renderer hardcodes its build root. Redirect a copy.
demo=~/projects/quintra-artifacts/suno-chip/v5-expressive
mkdir -p "$out/export"
sed 's|^V5 = SC / "v5-expressive"|V5 = Path(__file__).resolve().parent|' \
  "$demo/render_and_audit_v5.py" > "$out/render_and_audit_v5.py"
systemd-run --user --scope -p MemoryMax=6G python3 "$out/render_and_audit_v5.py"
```

The demo renderer and page builder are local tools outside this repository. Check the output against the current take before using the page builder. Never promote the historical manifest to the full soundtrack.

The arranger needs `numpy` and `mido`; the renderer needs `numpy`, `soundfile`, `scipy`, `pyboy`, `ffmpeg`/`soxr`. Published listening audio must come from SameBoy 16-bit, never PyBoy 2.7.0 audio (60 Hz zero-sample clicks + 8-bit hiss). PyBoy is only the APU/DAC register auditor.

Gate for every render (SKILL §5.15): 0 CH1/CH2 DAC pops, 0 SFX, 0 clipped samples, |dc| < 1e-4, 0 unintended off-grid attacks, 0 dead-air holds, CH2 − CH3 ≥ +3.0 dB.

## 6. Known gaps and next R&D priorities

1. **Land the driver in Quintra.** `quintra_v5_driver.patch` and the v5 song data currently live only in the `rom-build` worktree. Coordinate with Quintra's Claude lane `lane3` (intercom) and `@Quintra` for review, merge and release into `struktured-labs/quintra`; check ROM bank budget with the new exprs/arps/fxs tables, and run the game's own audio tests. Nothing in Quintra has been changed by this PR.
2. **Dynamic CH3 custom waveform switching per section.** v5 uses one `wave_shape` per song. Swapping wave tables between sections (or the *Oracle of Ages* loud/quiet pair, §5.4) would add bass color and motion.
3. **Vibrato / delayed-vibrato depth tuning on long CH2 holds.** Tune depth in cents per register (§5.7: ±2 steps at P ≥ 176, ±1 at 88–175, straight below 88) and delay per phrase, so long holds sing without wobbling fast passages.
4. **Stereo NR51 panning on GBC.** Sparing left/right placement or sweeps for CH1 arps, echo and noise hits (§5.5) for width on headphones and the Tesla display.
5. **Generalize the v5 arranger beyond Quintra GBC.** The arranger's track table and paths are Quintra-specific (`~/projects/quintra-artifacts/suno-chip/...`). Use the new `--config` option, then map v5 ideas to NES (pulse duty flicks, arps on the second pulse, triangle bass) and SNES (sampled equivalents) for Cowardly Irregular, Trinea DX, Penta Dragon DX, Ultima ROV DX and Mega Man SNES DX.
6. **Musical polish from listening.** Shadow Reaper and Briar Crown sit closest to the +3.0 dB floor; check by ear whether their bass could gain motion (§5.4) rather than level. Compare C (v5) against D (v4) on the three showcase tracks for Carmelo's verdict before promoting v5 into the shipped ROM.
7. **Keep the gold-standard floor.** Suno per-stem MIDI (no Demucs fallback) for every song, clean SameBoy 16-bit audio with zero pops/clicks, at or above the certified Briar Crown v3 render, moving toward human feel and Game Boy Legends arranging.

## 7. Rules to keep

- Never print, log or commit `SUNO_COOKIE`, `CLERK_CLIENT`, `CLERK_SESSION_ID` or API keys.
- Suno account: the Struktured Labs paid plan. Watch the monthly download/stem quota.
- $0 Gemini spend unless Carmelo approves.
- Work in persistent dirs under `~/projects/quintra-artifacts/suno-chip/`; cap heavy jobs at `MemoryMax=6G`.
