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
