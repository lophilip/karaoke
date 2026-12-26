"""Thin helpers around `pactl` (works on PulseAudio and on pipewire-pulse)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from .pw import OWN_PREFIX, Device


def _run(args: List[str], timeout: float = 5.0) -> subprocess.CompletedProcess:
    env = dict(os.environ, LC_ALL="C")  # stable, untranslated pactl output
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)


def server_info() -> Optional[Dict[str, str]]:
    """Parse `pactl info`. None if no server is reachable."""
    if not shutil.which("pactl"):
        return None
    try:
        r = _run(["pactl", "info"])
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    info = {}
    for line in r.stdout.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info[k.strip()] = v.strip()
    return info


def _list_blocks(kind: str) -> List[Dict[str, str]]:
    """Parse `pactl list <kind>` into dicts with 'index', 'Name', 'Description' and properties."""
    try:
        out = _run(["pactl", "list", kind]).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    blocks: List[Dict[str, str]] = []
    cur: Dict[str, str] = {}
    for line in out.splitlines():
        m = re.match(r"^\S.*#(\d+)\s*$", line)
        if m:
            cur = {"index": m.group(1)}
            blocks.append(cur)
            continue
        s = line.strip()
        pm = re.match(r'^([\w.\-]+) = "(.*)"$', s)
        if pm:
            cur[pm.group(1)] = pm.group(2)
        elif ":" in s:
            k, v = s.split(":", 1)
            cur.setdefault(k.strip(), v.strip())
    return blocks


def _devices(kind: str) -> List[Device]:
    devs = []
    for b in _list_blocks(kind):
        name = b.get("Name", "")
        if not name or name.startswith(OWN_PREFIX) or name.endswith(".monitor"):
            continue
        devs.append(Device(name, b.get("Description") or name))
    return sorted(devs, key=lambda d: d.description.lower())


def list_sources() -> List[Device]:
    return _devices("sources")


def list_sinks() -> List[Device]:
    return _devices("sinks")


def load_module(name: str, args: List[str]) -> Tuple[Optional[int], str]:
    try:
        r = _run(["pactl", "load-module", name, *args])
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    out = r.stdout.strip()
    if r.returncode == 0 and out.isdigit():
        return int(out), ""
    return None, (r.stderr or r.stdout).strip()


def unload_module(index: int) -> None:
    try:
        _run(["pactl", "unload-module", str(index)])
    except (OSError, subprocess.TimeoutExpired):
        pass


def unload_own_modules() -> None:
    """Remove leftovers from a previous run (e.g. after a crash)."""
    try:
        out = _run(["pactl", "list", "short", "modules"]).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and OWN_PREFIX in parts[2] and parts[0].isdigit():
            unload_module(int(parts[0]))


def find_sink_input(media_name: str) -> Optional[int]:
    for b in _list_blocks("sink-inputs"):
        if b.get("media.name") == media_name:
            return int(b["index"])
    return None


def set_sink_input_volume(index: int, linear: float) -> bool:
    pct = f"{max(0, round(linear * 100))}%"
    try:
        return _run(["pactl", "set-sink-input-volume", str(index), pct]).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# --------------------------------------------------------------------------- mixer
# System volumes shown in the GUI's mixer. The sound server is the single source of
# truth: nothing here is stored in our settings.

def _percent(block: Dict[str, str]) -> Optional[int]:
    found = re.findall(r"(\d+)%", block.get("Volume", ""))
    return max(map(int, found)) if found else None


def _music_streams() -> List[Dict[str, str]]:
    """Playback streams of other programs (browser etc.), without the karaoke app's own."""
    return [b for b in _list_blocks("sink-inputs")
            if not b.get("Driver", "").startswith("module-")
            and not any(OWN_PREFIX in v for v in b.values())]


def mixer_state(mic: str, speaker: str) -> Dict[str, Optional[int]]:
    """Volumes in percent (None = not available), plus 'mic_muted' as 0/1."""
    info = server_info() or {}
    state: Dict[str, Optional[int]] = {"mic_input": None, "music": None, "speaker": None,
                                       "mic_muted": 0}
    for b in _list_blocks("sources"):
        if b.get("Name") == (mic or info.get("Default Source")):
            state["mic_input"] = _percent(b)
            state["mic_muted"] = int(b.get("Mute") == "yes")
    for b in _list_blocks("sinks"):
        if b.get("Name") == (speaker or info.get("Default Sink")):
            state["speaker"] = _percent(b)
    music = [v for v in map(_percent, _music_streams()) if v is not None]
    state["music"] = max(music) if music else None
    return state


def set_mixer(which: str, percent: float, mic: str, speaker: str) -> None:
    """which: 'mic_input' (also unmutes the mic), 'music' or 'speaker'."""
    pct = f"{max(0, round(percent))}%"
    try:
        if which == "mic_input":
            _run(["pactl", "set-source-volume", mic or "@DEFAULT_SOURCE@", pct])
            _run(["pactl", "set-source-mute", mic or "@DEFAULT_SOURCE@", "0"])
        elif which == "speaker":
            _run(["pactl", "set-sink-volume", speaker or "@DEFAULT_SINK@", pct])
        elif which == "music":
            for b in _music_streams():
                _run(["pactl", "set-sink-input-volume", b["index"], pct])
    except (OSError, subprocess.TimeoutExpired):
        pass
