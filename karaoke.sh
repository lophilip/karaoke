#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'USAGE'
Simple karaoke recorder.

Usage:
  ./karaoke.sh --music MUSIC_FILE --lyrics LYRICS_FILE [--aftereffects OVERLAY_VIDEO] [--duration SECONDS]

Options:
  --music         Instrumental/song audio file used for playback.
  --lyrics        Lyrics subtitle file (for ffmpeg subtitles filter, e.g. .srt).
  --aftereffects  Optional After Effects rendered video overlay.
  --duration      Optional recording duration in seconds (default: 20).
  -h, --help      Show this help.
USAGE
}

MUSIC_FILE=""
LYRICS_FILE=""
AFTEREFFECTS_VIDEO=""
DURATION="20"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --music)
      MUSIC_FILE="${2:-}"
      shift 2
      ;;
    --lyrics)
      LYRICS_FILE="${2:-}"
      shift 2
      ;;
    --aftereffects)
      AFTEREFFECTS_VIDEO="${2:-}"
      shift 2
      ;;
    --duration)
      DURATION="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ -z "$MUSIC_FILE" || -z "$LYRICS_FILE" ]]; then
  echo "Both --music and --lyrics are required." >&2
  usage >&2
  exit 1
fi

if [[ ! -f "$MUSIC_FILE" ]]; then
  echo "Music file not found: $MUSIC_FILE" >&2
  exit 1
fi

if [[ ! -f "$LYRICS_FILE" ]]; then
  echo "Lyrics file not found: $LYRICS_FILE" >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffplay >/dev/null 2>&1; then
  echo "ffmpeg and ffplay are required." >&2
  exit 1
fi

AUDIO_BACKEND=""
if command -v pw-record >/dev/null 2>&1; then
  AUDIO_BACKEND="pipewire"
elif command -v parec >/dev/null 2>&1; then
  AUDIO_BACKEND="pulseaudio"
else
  echo "No supported audio capture tool found (need pw-record or parec)." >&2
  exit 1
fi

OUT_DIR="output"
mkdir -p "$OUT_DIR"
MIC_WAV="$OUT_DIR/mic.wav"
MIX_WAV="$OUT_DIR/mix.wav"
BASE_MP4="$OUT_DIR/base.mp4"
FINAL_MP4="$OUT_DIR/final.mp4"

echo "Using audio backend: $AUDIO_BACKEND"

echo "Starting music playback..."
ffplay -nodisp -autoexit -loglevel error "$MUSIC_FILE" >/dev/null 2>&1 &
PLAY_PID=$!

cleanup() {
  kill "$PLAY_PID" >/dev/null 2>&1 || true
}
trap cleanup EXIT

if [[ "$AUDIO_BACKEND" == "pipewire" ]]; then
  pw-record --rate 48000 --channels 1 --format s16 "$MIC_WAV" --target 0 --latency 50 --duration "$DURATION"
else
  timeout "$DURATION" parec --format=s16le --channels=1 --rate=48000 > "$MIC_WAV"
fi

wait "$PLAY_PID" || true

# Mix song + mic into one track.
ffmpeg -y -i "$MUSIC_FILE" -i "$MIC_WAV" -filter_complex "[0:a][1:a]amix=inputs=2:duration=first:weights=1 1" -c:a pcm_s16le "$MIX_WAV" >/dev/null 2>&1

# Create karaoke video with subtitle lyrics.
ffmpeg -y -f lavfi -i color=c=black:s=1280x720:d="$DURATION" -i "$MIX_WAV" -vf "subtitles='$LYRICS_FILE':force_style='FontName=Arial,FontSize=40,PrimaryColour=&H00FFFFFF&,OutlineColour=&H00000000&,BorderStyle=1,Outline=2,Shadow=1,Alignment=2'" -c:v libx264 -preset veryfast -c:a aac -shortest "$BASE_MP4" >/dev/null 2>&1

if [[ -n "$AFTEREFFECTS_VIDEO" ]]; then
  if [[ ! -f "$AFTEREFFECTS_VIDEO" ]]; then
    echo "After Effects overlay file not found: $AFTEREFFECTS_VIDEO" >&2
    exit 1
  fi
  echo "Applying After Effects overlay..."
  ffmpeg -y -i "$BASE_MP4" -i "$AFTEREFFECTS_VIDEO" -filter_complex "[0:v][1:v]overlay=shortest=1" -map 0:a -c:v libx264 -preset veryfast -c:a copy "$FINAL_MP4" >/dev/null 2>&1
else
  cp "$BASE_MP4" "$FINAL_MP4"
fi

echo "Done: $FINAL_MP4"
