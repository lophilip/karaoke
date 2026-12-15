#!/usr/bin/env bash
# Smoke-test the app on Ubuntu 20.04 (Python 3.8 + real PulseAudio 13) in Docker.
# No sound hardware is used: PulseAudio runs with a null sink.
#   ./docker/test-ubuntu20.04.sh
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -i -v "$PWD":/src:ro ubuntu:20.04 bash -s <<'EOF'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv pulseaudio pulseaudio-utils swh-plugins curl rsync sudo >/dev/null
useradd -m u
sudo -u u -H bash -s <<'INNER'
set -euo pipefail
export XDG_RUNTIME_DIR=/tmp/xdg-u; mkdir -p $XDG_RUNTIME_DIR; chmod 700 $XDG_RUNTIME_DIR
rsync -a --exclude venv --exclude __pycache__ /src/ ~/karoke/
cd ~/karoke
echo "== $(lsb_release -ds 2>/dev/null || grep PRETTY /etc/os-release)  /  $(python3 --version)"
pulseaudio --daemonize=yes --exit-idle-time=-1 --log-target=stderr -n \
  -L module-native-protocol-unix -L "module-null-sink sink_name=fake_speakers" \
  -L module-always-sink 2>/dev/null
sleep 1
pactl info | grep -E "Server (Name|Version)"
echo "== setup.sh"; ./setup.sh 2>&1 | tail -4
./venv/bin/pip show nicegui | grep Version
echo "== engine test"
./venv/bin/python - <<'PY'
import time
from karaoke.engine import KaraokeEngine
from karaoke import pulse
from karaoke.settings import Settings
e = KaraokeEngine(); print("backend:", e.backend_name, "|", e.backend_info)
assert e.backend_name == "pulseaudio"
print("sinks:", [d.name for d in e.list_sinks()])
s = Settings(mic="fake_speakers.monitor", speaker="fake_speakers", mic_volume=0.8, reverb_level=0.5)
ok = e.start(s); print("start:", ok, repr(e.last_error)); assert ok
print(pulse._run(["pactl","list","short","modules"]).stdout.strip())
def vol(n):
    i = pulse.find_sink_input(n); b=[x for x in pulse._list_blocks("sink-inputs") if x["index"]==str(i)][0]
    return b.get("Volume","?").split("/")[1].strip()
print("dry vol:", vol("karaoke_fx_dry"), " wet vol:", vol("karaoke_fx_wet"))
s.reverb_on=False; e.set_levels(s); print("reverb off -> wet vol:", vol("karaoke_fx_wet"))
s.roomsize=120; ok=e.rebuild_reverb(s); print("rebuild:", ok, repr(e.last_error)); assert ok
e.stop(); left = pulse._run(["pactl","list","short","modules"]).stdout.count("karaoke_fx")
print("leftover modules after stop:", left); assert left == 0
PY
echo "== GUI"
(timeout 20 ./run.sh --no-browser > /tmp/app.log 2>&1 &); sleep 10
echo "HTTP $(curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/)"
grep -iE "error|Traceback" /tmp/app.log || echo "no errors in app log"
INNER
EOF
