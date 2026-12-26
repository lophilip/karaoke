#!/usr/bin/env python3
"""Karaoke mixer: mic -> speakers with adjustable reverb, NiceGUI front end.

Run with ./run.sh (or ./venv/bin/python app.py), then open http://localhost:8080
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from dataclasses import asdict

from nicegui import Client, app, background_tasks, run, ui

from karaoke import pulse
from karaoke.engine import KaraokeEngine, levels, reverb_key, routing_key
from karaoke.i18n import LANGUAGES, tr, tr_error
from karaoke.settings import LATENCY_CHOICES, PA_LATENCY_CHOICES, PRESETS, Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("karaoke")

OPEN_BROWSER = "--no-browser" not in sys.argv
QUIT_GRACE = 15.0         # seconds without an open page before quitting (allows for reloads)
DEFAULT = "__default__"   # select key for "system default" device

settings = Settings.load()
engine = KaraokeEngine()

# What has been pushed to the audio engine so far (used to detect changes).
_applied = {"levels": None, "reverb": None, "routing": None}
_reverb_changed_at = 0.0
_saved = asdict(settings)


async def apply_loop() -> None:
    """Push settings changes to the engine: levels live, reverb debounced, routing restarts."""
    global _reverb_changed_at, _saved
    while True:
        await asyncio.sleep(0.08)
        try:
            if engine.running:
                rk, rv, lv = routing_key(settings), reverb_key(settings), levels(settings)
                if rk != _applied["routing"]:
                    await start_engine()
                elif rv != _applied["reverb"]:
                    if _reverb_changed_at == 0.0:
                        _reverb_changed_at = time.monotonic()
                    elif time.monotonic() - _reverb_changed_at > 0.4:  # wait until slider settles
                        _reverb_changed_at = 0.0
                        await run.io_bound(engine.rebuild_reverb, settings)
                        _applied["reverb"] = rv
                        _applied["levels"] = levels(settings)
                elif lv != _applied["levels"]:
                    await run.io_bound(engine.set_levels, settings)
                    _applied["levels"] = lv
            cur = asdict(settings)
            if cur != _saved:
                settings.save()
                _saved = cur
        except Exception:  # never let the loop die
            log.exception("apply loop error")


async def start_engine() -> None:
    await run.io_bound(engine.start, settings)
    _applied.update(levels=levels(settings), reverb=reverb_key(settings),
                    routing=routing_key(settings))


async def stop_engine() -> None:
    await run.io_bound(engine.stop)
    _applied.update(levels=None, reverb=None, routing=None)


async def quit_when_page_closed() -> None:
    """Exit once the last browser tab has been closed: there is no terminal to Ctrl-C."""
    last_seen = None  # stays None until a page has been opened for the first time
    while True:
        await asyncio.sleep(1)
        if any(c.has_socket_connection for c in list(Client.instances.values())):
            last_seen = time.monotonic()
        elif last_seen is not None and time.monotonic() - last_seen > QUIT_GRACE:
            log.info("page closed, quitting")
            app.shutdown()
            return


app.on_startup(lambda: background_tasks.create(apply_loop()))
if OPEN_BROWSER:
    app.on_startup(lambda: background_tasks.create(quit_when_page_closed()))
app.on_shutdown(engine.stop)


def T(key: str, **kw) -> str:
    """Translate into the current GUI language."""
    return tr(settings.language, key, **kw)


def device_options(devs) -> dict:
    opts = {DEFAULT: T("system_default")}
    opts.update({d.name: d.description for d in devs})
    return opts


def labeled_slider(label: str, attr: str, lo: float, hi: float, step: float, fmt) -> None:
    with ui.row().classes("w-full items-center no-wrap gap-3"):
        ui.label(label).classes("w-40 shrink-0")
        ui.slider(min=lo, max=hi, step=step).bind_value(settings, attr).classes("grow")
        ui.label().bind_text_from(settings, attr, backward=fmt).classes("w-20 text-right font-mono")


def system_mixer() -> None:
    """Sliders for system volumes. They follow changes made elsewhere (e.g. volume keys)."""
    sliders, pending = {}, {}
    busy = set()
    touched = 0.0

    async def push(which: str, value: float) -> None:
        nonlocal touched
        touched = time.monotonic()
        pending[which] = value
        if which in busy:
            return  # the call already running picks up the newest value
        busy.add(which)
        try:
            while which in pending:
                await run.io_bound(pulse.set_mixer, which, pending.pop(which),
                                   settings.mic, settings.speaker)
                touched = time.monotonic()
        finally:
            busy.discard(which)

    for which, label, top in (("music", "music", 100), ("speaker", "speaker_volume", 100),
                              ("mic_input", "mic_input", 150)):
        with ui.row().classes("w-full items-center no-wrap gap-3"):
            ui.label(T(label)).classes("w-40 shrink-0")
            slider = ui.slider(min=0, max=top, step=1, value=0).classes("grow")
            # Fires only when the user moves it, not when refresh() sets the value.
            slider.on("update:model-value", lambda e, w=which: push(w, e.args), throttle=0.1)
            ui.label().classes("w-20 text-right font-mono") \
                .bind_text_from(slider, "value", backward=lambda v: f"{v:.0f}%")
            sliders[which] = (slider, top)
    muted_label = ui.label(T("mic_muted")).classes("text-amber-400")
    muted_label.set_visibility(False)

    async def refresh() -> None:
        if busy or time.monotonic() - touched < 1.5:
            return
        started = time.monotonic()
        state = await run.io_bound(pulse.mixer_state, settings.mic, settings.speaker)
        if state is None or busy or touched > started:
            return  # shutting down, or the user moved a slider meanwhile
        for which, (slider, top) in sliders.items():
            slider.set_enabled(state[which] is not None)
            if state[which] is not None:
                slider.value = min(state[which], top)
        muted_label.set_visibility(bool(state["mic_muted"]))

    ui.timer(2.0, refresh)


@ui.page("/")
async def index() -> None:
    ui.dark_mode().enable()
    ui.page_title(T("title"))
    ui.query("body").classes("bg-slate-900")

    with ui.column().classes("w-full max-w-3xl mx-auto p-4 gap-4"):
        # ---------------------------------------------------------------- header
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(T("title")).classes("text-3xl font-bold")
            with ui.row().classes("items-center gap-3"):
                backend_badge = ui.badge(engine.backend_info or T("no_server")).props("outline")
                backend_badge.classes("text-sm")

                def change_language(e) -> None:
                    if e.value in LANGUAGES and e.value != rendered_lang:
                        settings.language = e.value
                        settings.save()
                        ui.navigate.to("/")  # redraw the page in the new language

                rendered_lang = settings.language
                ui.toggle(LANGUAGES, value=settings.language, on_change=change_language) \
                    .props("no-caps rounded")

                async def quit_app() -> None:
                    settings.save()
                    await stop_engine()
                    # Replace the page, so no "connection lost" message shows up.
                    ui.run_javascript(
                        "window.socket?.disconnect();"
                        "document.body.innerHTML = '<h1 style=\"color:white;text-align:center;"
                        "margin-top:30vh;font:2rem sans-serif\"></h1>';"
                        f"document.querySelector('h1').textContent = {json.dumps(T('quit_done'))};")
                    await asyncio.sleep(0.5)  # let the browser receive it
                    app.shutdown()

                ui.button(T("quit"), icon="power_settings_new", on_click=quit_app) \
                    .props("outline color=red no-caps")

        if not engine.available:
            with ui.card().classes("w-full bg-red-900"):
                ui.label(engine.last_error).classes("text-lg")
                ui.label(T("install_audio"))
            return

        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between"):
                status = ui.label().classes("text-xl")
                start_btn = ui.button().classes("text-lg px-6")
            error_label = ui.label().classes("text-amber-400")

            async def toggle() -> None:
                start_btn.disable()
                try:
                    if engine.running:
                        await stop_engine()
                    else:
                        await start_engine()
                        if not engine.running:
                            ui.notify(tr_error(settings.language, engine.last_error) or T("failed_start"),
                                      type="negative")
                finally:
                    start_btn.enable()
                    refresh_status()

            start_btn.on_click(toggle)

            def refresh_status() -> None:
                on = engine.running
                status.text = T("live", ms=engine.latency_ms(settings)) if on else T("stopped")
                status.classes(replace="text-xl " + ("text-green-400" if on else "text-slate-400"))
                start_btn.text = T("stop") if on else T("start")
                start_btn.props(f"color={'red' if on else 'green'}")
                error_label.text = tr_error(settings.language, engine.last_error)
                error_label.set_visibility(bool(engine.last_error))

            refresh_status()
            ui.timer(0.5, refresh_status)

        # ---------------------------------------------------------------- devices
        with ui.card().classes("w-full"):
            ui.label(T("devices")).classes("text-lg font-semibold")
            srcs, sinks = await run.io_bound(engine.list_sources), await run.io_bound(engine.list_sinks)
            to_key = lambda v: v or DEFAULT          # noqa: E731
            from_key = lambda v: "" if v in (None, DEFAULT) else v  # noqa: E731
            mic_sel = ui.select(device_options(srcs), label=T("microphone")).classes("w-full") \
                .bind_value(settings, "mic", forward=from_key, backward=to_key)
            spk_sel = ui.select(device_options(sinks), label=T("speakers")) \
                .classes("w-full").bind_value(settings, "speaker", forward=from_key, backward=to_key)

            async def refresh_devices() -> None:
                s2, k2 = await run.io_bound(engine.list_sources), await run.io_bound(engine.list_sinks)
                for sel, devs, cur in ((mic_sel, s2, settings.mic), (spk_sel, k2, settings.speaker)):
                    opts = device_options(devs)
                    if cur and cur not in opts:
                        opts[cur] = T("not_connected", name=cur)
                    sel.set_options(opts, value=to_key(cur))
                ui.notify(T("devices_refreshed"))

            ui.button(T("refresh_devices"), icon="refresh", on_click=refresh_devices).props("flat")
            for sel, cur in ((mic_sel, settings.mic), (spk_sel, settings.speaker)):
                if cur and cur not in sel.options:
                    sel.options[cur] = T("not_connected", name=cur)
                    sel.update()

        # ---------------------------------------------------------------- mixer
        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label(T("mixer")).classes("text-lg font-semibold")
                mute_btn = ui.button()

                def refresh_mute() -> None:
                    mute_btn.text = T("unmute") if settings.muted else T("mute")
                    mute_btn.props(f"icon={'mic_off' if settings.muted else 'mic'} "
                                   f"color={'red' if settings.muted else 'primary'}")

                def toggle_mute() -> None:
                    settings.muted = not settings.muted
                    refresh_mute()

                mute_btn.on_click(toggle_mute)
                refresh_mute()
            labeled_slider(T("mic_volume"), "mic_volume", 0, 2, 0.01, lambda v: f"{v * 100:.0f}%")
            system_mixer()
            ui.label(T("mixer_tip")).classes("text-sm text-slate-400")
            ui.label(T("feedback_tip")).classes("text-sm text-slate-400")

        # ---------------------------------------------------------------- reverb
        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label(T("reverb")).classes("text-lg font-semibold")
                ui.switch(T("on")).bind_value(settings, "reverb_on")
            with ui.row().classes("gap-2"):
                for name, preset in PRESETS.items():
                    ui.button(T("preset_" + name), on_click=lambda p=preset: [setattr(settings, k, v) for k, v in p.items()]) \
                        .props("outline")
            labeled_slider(T("reverb_level"), "reverb_level", 0, 1.5, 0.01, lambda v: f"{v * 100:.0f}%")
            labeled_slider(T("roomsize"), "roomsize", 1, 300, 1, lambda v: f"{v:.0f} m")
            labeled_slider(T("reverb_time"), "reverb_time", 0.1, 15, 0.1, lambda v: f"{v:.1f} s")
            labeled_slider(T("damping"), "damping", 0, 1, 0.01, lambda v: f"{v:.2f}")
            labeled_slider(T("bandwidth"), "bandwidth", 0, 1, 0.01, lambda v: f"{v:.2f}")
            labeled_slider(T("early"), "early_db", -70, 0, 1, lambda v: f"{v:.0f} dB")
            labeled_slider(T("tail"), "tail_db", -70, 0, 1, lambda v: f"{v:.0f} dB")
            ui.label(T("reverb_hint")).classes("text-sm text-slate-400")

        # ---------------------------------------------------------------- latency
        with ui.card().classes("w-full"):
            ui.label(T("latency")).classes("text-lg font-semibold")
            if engine.backend_name == "pipewire":
                ui.select({n: T("frames", n=n, ms=n / 48) for n in LATENCY_CHOICES},
                          label=T("pw_buffer")).classes("w-full").bind_value(settings, "latency")
            else:
                ui.select({n: f"{n} ms" for n in PA_LATENCY_CHOICES},
                          label=T("pa_latency")).classes("w-full") \
                    .bind_value(settings, "pa_latency_ms")
            ui.label(T("latency_hint")).classes("text-sm text-slate-400")


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(title="Karaoke Mixer", port=8080, reload=False, show=OPEN_BROWSER,
           dark=True, favicon="🎤")
