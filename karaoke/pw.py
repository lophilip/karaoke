"""Thin helpers around the PipeWire command line tools (pw-dump, pw-cli)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional

OWN_PREFIX = "karaoke_fx"


@dataclass
class Device:
    name: str          # node.name (stable identifier used for target.object)
    description: str   # human readable


def _run(args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def check_pipewire() -> tuple[bool, str]:
    """Return (ok, message). ok is False if PipeWire isn't usable."""
    for tool in ("pipewire", "pw-cli", "pw-dump"):
        if not shutil.which(tool):
            return False, f"'{tool}' not found. Install PipeWire (see README)."
    try:
        ver = _run(["pipewire", "--version"]).stdout
        m = re.search(r"libpipewire (\d+)\.(\d+)\.(\d+)", ver)
        version = tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
        info = _run(["pw-cli", "info", "0"])
        if info.returncode != 0 or "id: 0" not in info.stdout:
            return False, "PipeWire daemon is not running for this user."
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Could not talk to PipeWire: {e}"
    vstr = ".".join(map(str, version))
    if version < (0, 3, 60):
        return True, f"PipeWire {vstr} is old; >= 0.3.60 recommended (live controls may not work)."
    return True, f"PipeWire {vstr}"


def dump() -> list[dict]:
    try:
        out = _run(["pw-dump"], timeout=10).stdout
        return json.loads(out) if out.strip() else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _nodes(objs: list[dict]) -> list[dict]:
    return [o for o in objs if o.get("type") == "PipeWire:Interface:Node"]


def _devices(media_class: str) -> list[Device]:
    devs = []
    for n in _nodes(dump()):
        props = (n.get("info") or {}).get("props") or {}
        if props.get("media.class") != media_class:
            continue
        name = props.get("node.name", "")
        if not name or name.startswith(OWN_PREFIX):
            continue
        desc = props.get("node.description") or props.get("node.nick") or name
        devs.append(Device(name, desc))
    return sorted(devs, key=lambda d: d.description.lower())


def list_sources() -> list[Device]:
    return _devices("Audio/Source")


def list_sinks() -> list[Device]:
    return _devices("Audio/Sink")


def node_ids_by_name(names: list[str]) -> dict:
    """Map node.name -> id for the given names that currently exist."""
    wanted, found = set(names), {}
    for n in _nodes(dump()):
        name = ((n.get("info") or {}).get("props") or {}).get("node.name")
        if name in wanted:
            found[name] = n["id"]
    return found


def set_volume(node_id: int, linear: float, channels: int) -> bool:
    """Set a stream's volume live (all channels), via its Props param."""
    v = f"{max(0.0, linear):.4f}"
    pod = "{ mute = false channelVolumes = [ " + " ".join([v] * channels) + " ] }"
    try:
        r = _run(["pw-cli", "set-param", str(node_id), "Props", pod])
        return r.returncode == 0 and "rror" not in r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return False


def default_name(kind: str) -> Optional[str]:
    """kind: 'source' or 'sink'. Returns node.name of the current default."""
    key = "default.audio.source" if kind == "source" else "default.audio.sink"
    for o in dump():
        if o.get("type") != "PipeWire:Interface:Metadata":
            continue
        for entry in (o.get("metadata") or []):
            if entry.get("key") == key:
                val = entry.get("value")
                if isinstance(val, dict):
                    return val.get("name")
    return None
