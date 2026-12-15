#!/usr/bin/env bash
# One-time setup: creates a visible ./venv folder and installs the Python deps.
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import venv, ensurepip" 2>/dev/null; then
    echo "Python venv support is missing. Install it with:"
    echo "    sudo apt install python3-venv"
    exit 1
fi

if [ ! -d venv ]; then
    echo "Creating virtual environment in ./venv ..."
    python3 -m venv venv
fi
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt

echo
missing=()
[ -f /usr/lib/ladspa/gverb_1216.so ] || missing+=(swh-plugins)
if command -v pipewire >/dev/null && pactl info 2>/dev/null | grep -q PipeWire; then
    echo "Detected sound server: PipeWire ($(pipewire --version | grep -o 'libpipewire [0-9.]*' | head -1))"
elif pactl info >/dev/null 2>&1; then
    echo "Detected sound server: $(pactl info | grep 'Server Name' | cut -d: -f2- | xargs) $(pactl info | grep 'Server Version' | cut -d: -f2- | xargs)"
elif command -v pw-cli >/dev/null && pw-cli info 0 >/dev/null 2>&1; then
    echo "Detected sound server: PipeWire"
else
    echo "WARNING: no running PipeWire or PulseAudio server found."
    command -v pactl >/dev/null || missing+=(pulseaudio-utils)
fi

if [ ${#missing[@]} -gt 0 ]; then
    echo "Missing system packages for reverb/audio control. Install with:"
    echo "    sudo apt install ${missing[*]}"
else
    echo "All system packages present."
fi
echo
echo "Done. Start the app with:  ./run.sh"
