# karaoke

Simple karaoke script made with Claude Code. It supports:
- **After Effects** exported overlay video (optional)
- **PipeWire** mic capture via `pw-record`
- **PulseAudio** mic capture fallback via `parec`

## Requirements

- Linux
- `ffmpeg` (includes `ffplay`)
- One mic recorder:
  - `pw-record` (PipeWire), or
  - `parec` (PulseAudio)

## Usage

```bash
./karaoke.sh --music /path/to/song.mp3 --lyrics /path/to/lyrics.srt
```

Optional After Effects overlay and custom duration:

```bash
./karaoke.sh \
  --music /path/to/song.mp3 \
  --lyrics /path/to/lyrics.srt \
  --aftereffects /path/to/aftereffects-overlay.mp4 \
  --duration 30
```

Output is written to:

- `output/final.mp4`

A sample subtitle file is included at:

- `example-lyrics.srt`
