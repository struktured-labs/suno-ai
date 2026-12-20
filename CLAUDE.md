# suno-ai — Struktured Labs Music Pipeline

Personal music production pipeline: ideas → Suno AI generation → post-processing → SoundCloud.

## Architecture

- `src/suno_ai/browser.py` — Playwright automation for suno.com (persistent browser profile, cookie injection, network interception for audio URLs, hCaptcha detection)
- `src/suno_ai/manifest.py` — Pydantic-backed JSON manifest (`data/manifest.json`) for tracking all generated tracks with metadata
- `src/suno_ai/postprocess.py` — ffmpeg-based audio post-processing (normalize, trim, fade, concat, format conversion)
- `src/suno_ai/cli.py` — Click CLI (`suno` command) for generation, listing, tagging, post-processing, playback

## Workflow

1. **Generate**: `suno generate my-track --title "Track Name" --style "genre tags" --lyrics "..." --idea "original concept"`
2. **Review**: `suno list` / `suno play my-track`
3. **Rate/Tag**: `suno tag my-track --rating 4 --tag ambient --tag chill`
4. **Post-process**: `suno postprocess my-track --normalize --fade-out 3`
5. **Upload**: (future) SoundCloud integration via lmms-ai's soundcloud-mcp-server

## Related Projects

- `../cowir-sfx` — SFX/music generation for Cowardly Irregular (Suno browser automation, ElevenLabs)
- `../lmms-ai` — LMMS DAW MCP server + SoundCloud MCP server
- `../suno-api` — Next.js API wrapper for Suno with 2Captcha CAPTCHA solving

## Setup

```bash
source setenv.sh  # SUNO_COOKIE env var
uv sync
playwright install chromium
suno login  # first time — opens browser for manual login
```

## Key Conventions

- Audio output goes to `output/` (gitignored, large files)
- Manifest at `data/manifest.json` (tracked in git — metadata only, not audio)
- Browser profile cached in `tmp/browser-profile/` (gitignored)
- Use `--format flac` (default) for lossless; `--format mp3` for sharing
- Always run `source setenv.sh` before any suno commands

## Skills

- `skills/suno-retro-chip-music/SKILL.md` — compose with Suno, then arrange for GB/GBC, NES, or SNES sound hardware.
