"""Audio engine: routes the microphone to the speakers with optional reverb.

Two signal paths, identical on both backends:

    mic ──► dry loopback ─────────────────────► speakers   (volume = mic volume)
    mic ──► GVerb reverb (wet only, LADSPA) ──► speakers   (volume = mic volume x reverb level)

No audio passes through Python. Python only sets up the routing and changes
stream volumes. Volume, mute and reverb on/off change live. Reverb character
(room size, decay, ...) rebuilds only the reverb path, so the dry voice keeps
playing.

Backends:
  * PipeWireBackend:  two child processes `pipewire -c <conf>` (module-loopback
                      and module-filter-chain), with volumes set by `pw-cli`.
  * PulseBackend:     `pactl load-module` module-loopback / module-ladspa-sink,
                      with volumes set by `pactl set-sink-input-volume`.
"""
from __future__ import annotations

import atexit
import ctypes
import logging
import math
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from typing import List, Optional, Tuple

from . import pulse, pw
from .settings import CONFIG_DIR, Settings

log = logging.getLogger("karaoke")

GVERB_LIB = "/usr/lib/ladspa/gverb_1216.so"
GVERB_MISSING = "GVerb reverb plugin missing. Install it with: sudo apt install swh-plugins"

DRY_IN, DRY_OUT = "karaoke_fx_dry_in", "karaoke_fx_dry_out"
WET_IN, WET_OUT = "karaoke_fx_wet_in", "karaoke_fx_wet_out"
PA_WET_SINK = "karaoke_fx_reverb"
PA_DRY_STREAM, PA_WET_STREAM = "karaoke_fx_dry", "karaoke_fx_wet"


def levels(s: Settings) -> Tuple[float, float]:
    """(dry, wet) stream volumes as fractions of 100%, on PulseAudio's cubic scale."""
    vol = 0.0 if s.muted else max(0.0, s.mic_volume)
    wet = vol * s.reverb_level if s.reverb_on else 0.0
    return vol, wet


def reverb_key(s: Settings) -> tuple:
    return (s.roomsize, s.reverb_time, s.damping, s.bandwidth, s.early_db, s.tail_db)


def routing_key(s: Settings) -> tuple:
    return (s.mic, s.speaker, s.latency, s.pa_latency_ms)


# --------------------------------------------------------------------------- detection

def detect_backend() -> Tuple[Optional[str], str]:
    """Return (backend, description). backend is 'pipewire', 'pulseaudio' or None.

    The KARAOKE_BACKEND environment variable (pipewire|pulseaudio) overrides detection.
    """
    forced = os.environ.get("KARAOKE_BACKEND", "").strip().lower()
    info = pulse.server_info()
    server = (info or {}).get("Server Name", "")
    pw_ok, pw_msg = pw.check_pipewire() if shutil.which("pipewire") else (False, "PipeWire not installed")

    if forced in ("pipewire", "pw"):
        return ("pipewire", pw_msg + " (forced)") if pw_ok else (None, pw_msg)
    if forced in ("pulseaudio", "pulse", "pa"):
        if info:
            return "pulseaudio", f"{server} {info.get('Server Version', '')} (forced)".strip()
        return None, "PulseAudio server not reachable (is pulseaudio-utils installed?)"

    if pw_ok and (not info or "PipeWire" in server):
        return "pipewire", pw_msg
    if info:
        return "pulseaudio", f"PulseAudio {info.get('Server Version', '')}".strip()
    return None, "Neither PipeWire nor PulseAudio is running. " + pw_msg


# --------------------------------------------------------------------------- PipeWire

def _set_pdeathsig() -> None:
    """Child gets SIGTERM if its parent dies, so nothing is left behind after a crash."""
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except OSError:
        pass


class _Spawner:
    """Starts child processes from one thread that lives as long as the app.

    PR_SET_PDEATHSIG fires when the *thread* that forked the child exits, not the
    process. The GUI calls the engine from short-lived worker threads, so spawning
    there would kill the child as soon as that worker finished. One permanent
    spawner thread keeps the crash cleanup without that side effect.
    """

    def __init__(self) -> None:
        self._jobs: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._loop, name="karaoke-spawner", daemon=True).start()

    def _loop(self) -> None:
        while True:
            args, kwargs, fut = self._jobs.get()
            try:
                fut.set_result(subprocess.Popen(args, preexec_fn=_set_pdeathsig, **kwargs))
            except BaseException as e:  # hand the error back to the caller
                fut.set_exception(e)

    def popen(self, args: List[str], **kwargs) -> subprocess.Popen:
        fut: Future = Future()
        self._jobs.put((args, kwargs, fut))
        return fut.result(timeout=10)


_spawner: Optional[_Spawner] = None
_spawner_lock = threading.Lock()


def _popen(args: List[str], **kwargs) -> subprocess.Popen:
    global _spawner
    with _spawner_lock:
        if _spawner is None:
            _spawner = _Spawner()
    return _spawner.popen(args, **kwargs)


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


_CONF_HEAD = """# Generated by the karaoke app; overwritten on every start.
context.properties = {
    log.level = 2
}
context.spa-libs = {
    audio.convert.* = audioconvert/libspa-audioconvert
    support.*       = support/libspa-support
}
context.modules = [
    { name = libpipewire-module-rt
        args = { nice.level = -11 }
        flags = [ ifexists nofail ]
    }
    { name = libpipewire-module-protocol-native }
    { name = libpipewire-module-client-node }
    { name = libpipewire-module-adapter }
"""

_STREAM_COMMON = """
                state.restore-props  = false
                state.restore-target = false"""


def _target(name: str) -> str:
    return f"\n                target.object = {_q(name)}" if name else ""


def render_dry_conf(s: Settings) -> str:
    lat = f"{int(s.latency)}/48000"
    return _CONF_HEAD + f"""    {{ name = libpipewire-module-loopback
        args = {{
            node.description = "Karaoke mic (dry)"
            capture.props = {{
                node.name      = "{DRY_IN}"
                audio.position = [ MONO ]
                node.latency   = {lat}{_target(s.mic)}{_STREAM_COMMON}
            }}
            playback.props = {{
                node.name      = "{DRY_OUT}"
                media.name     = "Karaoke mic (dry)"
                audio.position = [ MONO ]
                node.latency   = {lat}{_target(s.speaker)}{_STREAM_COMMON}
            }}
        }}
    }}
]
"""


def render_wet_conf(s: Settings) -> str:
    lat = f"{int(s.latency)}/48000"
    return _CONF_HEAD + f"""    {{ name = libpipewire-module-filter-chain
        args = {{
            node.description = "Karaoke mic (reverb)"
            media.name       = "Karaoke mic (reverb)"
            filter.graph = {{
                nodes = [
                    {{ type = ladspa name = rev plugin = {_q(GVERB_LIB)} label = gverb
                        control = {{
                            "Roomsize (m)"                = {s.roomsize:.3f}
                            "Reverb time (s)"             = {s.reverb_time:.3f}
                            "Damping"                     = {s.damping:.3f}
                            "Input bandwidth"             = {s.bandwidth:.3f}
                            "Dry signal level (dB)"       = -70.0
                            "Early reflection level (dB)" = {s.early_db:.2f}
                            "Tail level (dB)"             = {s.tail_db:.2f}
                        }}
                    }}
                ]
                inputs  = [ "rev:Input" ]
                outputs = [ "rev:Left output" "rev:Right output" ]
            }}
            capture.props = {{
                node.name      = "{WET_IN}"
                audio.channels = 1
                audio.position = [ MONO ]
                node.latency   = {lat}{_target(s.mic)}{_STREAM_COMMON}
            }}
            playback.props = {{
                node.name      = "{WET_OUT}"
                audio.channels = 2
                audio.position = [ FL FR ]
                node.latency   = {lat}{_target(s.speaker)}{_STREAM_COMMON}
            }}
        }}
    }}
]
"""


class _Child:
    """One `pipewire -c <conf>` process hosting some of our nodes."""

    def __init__(self, tag: str, node_names: List[str]):
        self.tag = tag
        self.node_names = node_names
        self.conf = CONFIG_DIR / f"pw-{tag}.conf"
        self.logfile = CONFIG_DIR / f"pw-{tag}.log"
        self.proc: Optional[subprocess.Popen] = None
        self.ids: dict = {}

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, conf_text: str) -> str:
        """Start the process; returns '' on success or an error message."""
        self.stop()
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.conf.write_text(conf_text)
        with open(self.logfile, "w") as logf:
            try:
                self.proc = _popen(["pipewire", "-c", str(self.conf)], stdout=logf,
                                   stderr=subprocess.STDOUT)
            except OSError as e:
                self.proc = None
                return f"Could not start pipewire: {e}"
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                self.proc = None
                return f"PipeWire {self.tag} path exited: {self._tail()}"
            ids = pw.node_ids_by_name(self.node_names)
            if len(ids) == len(self.node_names):
                self.ids = ids
                return ""
            time.sleep(0.1)
        self.stop()
        return f"PipeWire {self.tag} nodes did not appear: {self._tail()}"

    def _tail(self) -> str:
        try:
            lines = [l for l in self.logfile.read_text().splitlines() if l.strip()]
            return " | ".join(lines[-3:]) or "(no output)"
        except OSError:
            return "(no log)"

    def stop(self) -> None:
        p, self.proc, self.ids = self.proc, None, {}
        if p is None or p.poll() is not None:
            return
        p.terminate()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=2)


class PipeWireBackend:
    name = "pipewire"

    def __init__(self) -> None:
        self.dry = _Child("dry", [DRY_IN, DRY_OUT])
        self.wet = _Child("wet", [WET_IN, WET_OUT])

    @property
    def running(self) -> bool:
        return self.dry.alive

    def list_sources(self) -> List[pw.Device]:
        return pw.list_sources()

    def list_sinks(self) -> List[pw.Device]:
        return pw.list_sinks()

    def latency_ms(self, s: Settings) -> float:
        return s.latency / 48.0

    def start(self, s: Settings) -> str:
        err = self.dry.start(render_dry_conf(s))
        if err:
            return err
        err = self._start_wet(s)
        self.set_levels(s)
        return err

    def _start_wet(self, s: Settings) -> str:
        if not Path(GVERB_LIB).exists():
            self.wet.stop()
            return GVERB_MISSING
        # Start muted, then set the real level: avoids a loud blip on rebuild.
        err = self.wet.start(render_wet_conf(s))
        if not err:
            pw.set_volume(self.wet.ids[WET_OUT], 0.0, channels=2)
        return err

    def rebuild_reverb(self, s: Settings) -> str:
        if not self.running:
            return ""
        err = self._start_wet(s)
        self.set_levels(s)
        return err

    def set_levels(self, s: Settings) -> bool:
        # PipeWire takes linear gain. Cube the mic volume to match the PulseAudio (and
        # desktop) volume scale, so that 200% is +18 dB on both backends, not +6 dB here.
        dry = levels(s)[0] ** 3
        wet = dry * s.reverb_level if s.reverb_on else 0.0
        ok = True
        if DRY_OUT in self.dry.ids:
            ok &= pw.set_volume(self.dry.ids[DRY_OUT], dry, channels=1)
        if WET_OUT in self.wet.ids:
            ok &= pw.set_volume(self.wet.ids[WET_OUT], wet, channels=2)
        return ok

    def stop(self) -> None:
        self.wet.stop()
        self.dry.stop()


# --------------------------------------------------------------------------- PulseAudio

class PulseBackend:
    name = "pulseaudio"

    def __init__(self) -> None:
        self.dry_mod: Optional[int] = None
        self.wet_sink_mod: Optional[int] = None
        self.wet_loop_mod: Optional[int] = None

    @property
    def running(self) -> bool:
        return self.dry_mod is not None

    def list_sources(self) -> List[pw.Device]:
        return pulse.list_sources()

    def list_sinks(self) -> List[pw.Device]:
        return pulse.list_sinks()

    def latency_ms(self, s: Settings) -> float:
        return float(s.pa_latency_ms)

    def _loopback_args(self, s: Settings, sink: str, stream: str) -> List[str]:
        args = [f"latency_msec={int(s.pa_latency_ms)}",
                "source_dont_move=true", "sink_dont_move=true",
                f"sink_input_properties=media.name={stream}",
                f"source_output_properties=media.name={stream}"]
        if s.mic:
            args.append(f"source={s.mic}")
        if sink:
            args.append(f"sink={sink}")
        return args

    def start(self, s: Settings) -> str:
        self.stop()
        pulse.unload_own_modules()
        self.dry_mod, err = pulse.load_module("module-loopback",
                                              self._loopback_args(s, s.speaker, PA_DRY_STREAM))
        if self.dry_mod is None:
            return f"Could not load module-loopback: {err}"
        err = self._start_wet(s)
        self.set_levels(s)
        return err

    def _start_wet(self, s: Settings) -> str:
        self._stop_wet()
        if not Path(GVERB_LIB).exists():
            return GVERB_MISSING
        control = ",".join(f"{v:g}" for v in (s.roomsize, s.reverb_time, s.damping, s.bandwidth,
                                              -70, s.early_db, s.tail_db))
        # GVerb is 1-in / 2-out. PulseAudio needs the channel count to divide evenly by
        # both port counts, so use a stereo sink: one GVerb instance fed from the left
        # channel (the mono mic is upmixed to both), giving true stereo reverb output.
        args = [f"sink_name={PA_WET_SINK}", "sink_properties=device.description=Karaoke_Reverb",
                "plugin=gverb_1216", "label=gverb", f"control={control}",
                "channels=2", "channel_map=front-left,front-right"]
        if s.speaker:
            args.append(f"sink_master={s.speaker}")
        self.wet_sink_mod, err = pulse.load_module("module-ladspa-sink", args)
        if self.wet_sink_mod is None:
            return f"Reverb unavailable (module-ladspa-sink failed: {err}); dry mic still works."
        self.wet_loop_mod, err = pulse.load_module(
            "module-loopback", self._loopback_args(s, PA_WET_SINK, PA_WET_STREAM))
        if self.wet_loop_mod is None:
            self._stop_wet()
            return f"Could not load reverb loopback: {err}"
        idx = self._wait_sink_input(PA_WET_STREAM)
        if idx is not None:
            pulse.set_sink_input_volume(idx, 0.0)
        return ""

    def _wait_sink_input(self, stream: str, timeout: float = 2.0) -> Optional[int]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            idx = pulse.find_sink_input(stream)
            if idx is not None:
                return idx
            time.sleep(0.1)
        return None

    def rebuild_reverb(self, s: Settings) -> str:
        if not self.running:
            return ""
        err = self._start_wet(s)
        self.set_levels(s)
        return err

    def set_levels(self, s: Settings) -> bool:
        dry, wet = levels(s)
        ok = True
        idx = self._wait_sink_input(PA_DRY_STREAM, timeout=1.0)
        if idx is not None:
            ok &= pulse.set_sink_input_volume(idx, dry)
        if self.wet_loop_mod is not None:
            idx = self._wait_sink_input(PA_WET_STREAM, timeout=1.0)
            if idx is not None:
                ok &= pulse.set_sink_input_volume(idx, wet)
        return ok

    def _stop_wet(self) -> None:
        for attr in ("wet_loop_mod", "wet_sink_mod"):
            idx = getattr(self, attr)
            if idx is not None:
                pulse.unload_module(idx)
                setattr(self, attr, None)

    def stop(self) -> None:
        self._stop_wet()
        if self.dry_mod is not None:
            pulse.unload_module(self.dry_mod)
            self.dry_mod = None


# --------------------------------------------------------------------------- facade

class KaraokeEngine:
    """Thread-safe facade used by the GUI."""

    def __init__(self) -> None:
        self.backend_name, self.backend_info = detect_backend()
        self.backend = (PipeWireBackend() if self.backend_name == "pipewire"
                        else PulseBackend() if self.backend_name == "pulseaudio" else None)
        self.last_error = "" if self.backend else self.backend_info
        self._lock = threading.Lock()
        atexit.register(self.stop)

    @property
    def available(self) -> bool:
        return self.backend is not None

    @property
    def running(self) -> bool:
        return bool(self.backend and self.backend.running)

    def latency_ms(self, s: Settings) -> float:
        return self.backend.latency_ms(s) if self.backend else math.nan

    def list_sources(self) -> List[pw.Device]:
        return self.backend.list_sources() if self.backend else []

    def list_sinks(self) -> List[pw.Device]:
        return self.backend.list_sinks() if self.backend else []

    def _do(self, fn, *args) -> bool:
        if not self.backend:
            return False
        with self._lock:
            err = fn(*args)
        if isinstance(err, str):
            self.last_error = err
            if err:
                log.warning(err)
            return not err
        return bool(err)

    def start(self, s: Settings) -> bool:
        return self._do(self.backend.start, s) if self.backend else False

    def rebuild_reverb(self, s: Settings) -> bool:
        return self._do(self.backend.rebuild_reverb, s) if self.backend else False

    def set_levels(self, s: Settings) -> bool:
        if not self.backend or not self.backend.running:
            return False
        with self._lock:
            return self.backend.set_levels(s)

    def stop(self) -> None:
        if self.backend:
            with self._lock:
                self.backend.stop()
