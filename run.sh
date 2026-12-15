#!/usr/bin/env bash
# Launch the karaoke mixer. Opens http://localhost:8080 in your browser.
#
#   ./run.sh                 start the app
#   ./run.sh --no-browser    start without opening a browser tab
#   KARAOKE_BACKEND=pulseaudio ./run.sh    force a backend (or: pipewire)
#
# On first run it creates the ./venv virtual environment automatically.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ ! -x venv/bin/python ] || ! venv/bin/python -c "import nicegui" 2>/dev/null; then
    echo "First run: setting up the Python environment..."
    ./setup.sh
fi

exec ./venv/bin/python app.py "$@"
