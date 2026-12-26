"""User settings, persisted to ~/.config/karaoke/settings.json."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "karaoke"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

LATENCY_CHOICES = [64, 128, 256, 512]   # PipeWire, frames at 48 kHz
PA_LATENCY_CHOICES = [10, 20, 30, 50]   # PulseAudio, milliseconds


@dataclass
class Settings:
    # interface
    language: str = "en"             # "en" or "zh" (Simplified Chinese)

    # routing
    mic: str = ""                    # source node/device name, "" = system default
    speaker: str = ""                # sink node/device name, "" = system default
    latency: int = 128               # PipeWire: quantum in frames @ 48 kHz (128 = 2.7 ms)
    pa_latency_ms: int = 20          # PulseAudio: module-loopback latency in ms

    # levels
    mic_volume: float = 1.0          # 0..2, cubic like desktop volume controls (2 = +18 dB)
    muted: bool = False

    # reverb (GVerb)
    reverb_on: bool = True
    reverb_level: float = 0.35       # wet gain relative to mic volume, 0..1.5
    roomsize: float = 30.0           # metres, 1..300
    reverb_time: float = 2.0         # seconds, 0.1..30
    damping: float = 0.5             # 0..1
    bandwidth: float = 0.75          # 0..1
    early_db: float = -12.0          # -70..0
    tail_db: float = -15.0           # -70..0

    def save(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(SETTINGS_FILE.read_text())
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in data.items() if k in known})
        s.mic = s.mic or ""
        s.speaker = s.speaker or ""
        return s


PRESETS = {
    "Small room": dict(reverb_on=True, reverb_level=0.25, roomsize=12.0, reverb_time=0.8,
                       damping=0.6, bandwidth=0.8, early_db=-10.0, tail_db=-18.0),
    "Hall": dict(reverb_on=True, reverb_level=0.35, roomsize=40.0, reverb_time=2.2,
                 damping=0.5, bandwidth=0.75, early_db=-12.0, tail_db=-15.0),
    "Cathedral": dict(reverb_on=True, reverb_level=0.45, roomsize=150.0, reverb_time=6.0,
                      damping=0.35, bandwidth=0.7, early_db=-15.0, tail_db=-12.0),
    "Off": dict(reverb_on=False),
}
