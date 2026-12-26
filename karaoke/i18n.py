"""GUI text in English and Simplified Chinese.

Usage: tr(lang, "key", **format_args). Unknown keys fall back to English, then to the key.
"""
from __future__ import annotations

LANGUAGES = {"en": "English", "zh": "中文"}

STRINGS = {
    "en": {
        "title": "Karaoke Mixer",
        "no_server": "no audio server",
        "install_audio": "Install PipeWire or PulseAudio and restart the app (see README.md).",
        "live": "● Live: mic → speakers  (~{ms:.1f} ms buffer)",
        "stopped": "○ Stopped",
        "start": "Start",
        "quit": "Quit",
        "quit_done": "Karaoke Mixer is off. You can close this tab now.",
        "stop": "Stop",
        "failed_start": "Failed to start",
        "devices": "Devices",
        "microphone": "Microphone",
        "speakers": "Speakers (same output YouTube uses)",
        "system_default": "System default",
        "not_connected": "{name} (not connected)",
        "refresh_devices": "Refresh devices",
        "devices_refreshed": "Device list refreshed",
        "mute": "Mute mic",
        "unmute": "Unmute",
        "mixer": "Mixer",
        "mic_input": "Microphone input",
        "music": "Music",
        "speaker_volume": "Speakers",
        "mic_muted": "The microphone is muted in the system settings. "
                     "Move the Microphone input slider to turn it on.",
        "mixer_tip": "Voice too quiet? Turn Music down first, then turn Voice up.",
        "mic_volume": "Voice",
        "feedback_tip": "Tip: use headphones, or keep the mic away from the speakers, "
                        "or it will howl (feedback).",
        "reverb": "Reverb",
        "on": "On",
        "preset_Small room": "Small room",
        "preset_Hall": "Hall",
        "preset_Cathedral": "Cathedral",
        "preset_Off": "Off",
        "reverb_level": "Reverb level",
        "roomsize": "Room size",
        "reverb_time": "Reverb time",
        "damping": "Damping",
        "bandwidth": "Brightness (bandwidth)",
        "early": "Early reflections",
        "tail": "Tail level",
        "reverb_hint": "Level and on/off change instantly. Room/time/damping changes rebuild the "
                       "reverb (your dry voice keeps playing).",
        "latency": "Latency",
        "frames": "{n} frames  ({ms:.1f} ms)",
        "pw_buffer": "PipeWire buffer",
        "pa_latency": "PulseAudio loopback latency",
        "latency_hint": "Don't add a delay between your mic and the speakers. Lower is better: "
                        "your voice should come back right away. Choose the lowest setting that "
                        "doesn't crackle. YouTube's audio is already in sync with its video, so "
                        "nothing needs lining up.",
        "err_gverb": "Reverb plugin missing. Install it with: sudo apt install swh-plugins",
        "err_reverb_unavailable": "Reverb is unavailable; the plain mic still works.",
    },
    "zh": {
        "title": "卡拉OK混音器",
        "no_server": "未找到音频服务",
        "install_audio": "请安装 PipeWire 或 PulseAudio，然后重新启动程序（见 README.md）。",
        "live": "● 正在使用：麦克风 → 音箱（缓冲约 {ms:.1f} 毫秒）",
        "stopped": "○ 已停止",
        "start": "开始",
        "quit": "退出",
        "quit_done": "卡拉OK混音器已关闭，现在可以关闭此标签页。",
        "stop": "停止",
        "failed_start": "启动失败",
        "devices": "设备",
        "microphone": "麦克风",
        "speakers": "音箱（与 YouTube 使用相同的输出）",
        "system_default": "系统默认",
        "not_connected": "{name}（未连接）",
        "refresh_devices": "刷新设备",
        "devices_refreshed": "设备列表已刷新",
        "mute": "麦克风静音",
        "unmute": "取消静音",
        "mixer": "调音台",
        "mic_input": "麦克风输入",
        "music": "音乐",
        "speaker_volume": "音箱",
        "mic_muted": "麦克风在系统设置中已静音。移动“麦克风输入”滑块即可开启。",
        "mixer_tip": "人声太小？请先调低音乐，再调高人声。",
        "mic_volume": "人声",
        "feedback_tip": "提示：请戴耳机，或让麦克风远离音箱，否则会产生啸叫。",
        "reverb": "混响",
        "on": "开",
        "preset_Small room": "小房间",
        "preset_Hall": "大厅",
        "preset_Cathedral": "教堂",
        "preset_Off": "关闭",
        "reverb_level": "混响音量",
        "roomsize": "房间大小",
        "reverb_time": "混响时间",
        "damping": "阻尼",
        "bandwidth": "明亮度（带宽）",
        "early": "早期反射",
        "tail": "尾音音量",
        "reverb_hint": "音量和开关会立即生效。调整房间大小、时间、阻尼等会重新建立混响"
                       "（原声不会中断）。",
        "latency": "延迟",
        "frames": "{n} 帧（{ms:.1f} 毫秒）",
        "pw_buffer": "PipeWire 缓冲",
        "pa_latency": "PulseAudio 回环延迟",
        "latency_hint": "麦克风和音箱之间不需要加延迟，越低越好：声音应该立即传回。"
                        "请选择不会出现爆音的最低设置。YouTube 的声音已经和画面同步，无需对齐。",
        "err_gverb": "缺少混响插件。请安装：sudo apt install swh-plugins",
        "err_reverb_unavailable": "混响不可用；麦克风原声仍可正常使用。",
    },
}


def tr(lang: str, key: str, **kw) -> str:
    text = STRINGS.get(lang, {}).get(key) or STRINGS["en"].get(key) or key
    return text.format(**kw) if kw else text


def tr_error(lang: str, msg: str) -> str:
    """Translate the engine's common error messages; others stay as-is (technical detail)."""
    if not msg:
        return ""
    if msg.startswith("GVerb reverb plugin missing"):
        return tr(lang, "err_gverb")
    if msg.startswith("Reverb unavailable"):
        return tr(lang, "err_reverb_unavailable") + ("" if lang == "en" else f"  ({msg})")
    return msg
