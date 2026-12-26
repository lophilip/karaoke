# Karaoke Mixer

Sends your microphone to your speakers, mixed with whatever else is playing (YouTube in the browser, etc.), with reverb you can adjust or turn off. Python + NiceGUI front end. The audio itself is handled by **PipeWire** or **PulseAudio**, whichever is running; the app detects it automatically.

```
mic ──► dry loopback ───────────────────► speakers   (Voice)
mic ──► GVerb reverb (wet only) ────────► speakers   (Voice × Reverb level)
YouTube / browser ──────────────────────► speakers   (unchanged)
```

No audio passes through Python. Python only sets up the routing and changes volumes, so latency stays low and nothing glitches if the GUI is busy.

## Install

```bash
sudo apt install python3-venv swh-plugins      # swh-plugins provides the GVerb reverb
./setup.sh                                     # creates ./venv (a visible folder) and installs NiceGUI
./run.sh                                       # opens http://localhost:8080
```

Options: `./run.sh --no-browser` doesn't open a browser tab. `KARAOKE_BACKEND=pulseaudio ./run.sh` (or `pipewire`) overrides detection.

Settings are saved to `~/.config/karaoke/settings.json`.

### Dock icon (Ubuntu)

```bash
./install-launcher.sh      # no sudo; run it as the person who will use the app
```

This runs the setup, adds **Karaoke Mixer** to the applications menu and pins it to the dock. The icon runs `run.sh`. Press **Quit** to turn everything off, or close the browser tab: the app quits by itself about 15 seconds later (not with `--no-browser`). Run the script again if you move the folder.

## Use

1. Pick your **Microphone** and **Speakers**. Use the same output your browser plays YouTube through, or leave both on *System default*.
2. Press **Start** and play a karaoke video.
3. Balance the sound in the **Mixer**: **Voice** (up to 200%, +18 dB), **Music** (every other program that is playing), **Speakers** and **Microphone input**. The last three are the system's own volumes, so they stay changed after you quit. Then turn **Reverb** on or off, pick a preset, or fine-tune room size, reverb time, damping and the other sliders.
   * Volume, mute and reverb on/off change instantly.
   * Room size, time, damping, brightness, early and tail settings rebuild just the reverb path about 0.4 s after you let go of the slider. Your dry voice keeps playing.
4. **Use headphones**, or keep the mic away from the speakers. Otherwise you'll get feedback howl.

## Should there be a delay between mic and speakers?

**No.** You want the shortest possible delay. Hearing yourself more than about 20–30 ms late is distracting and throws off your timing. YouTube's audio is already in sync with its video, so the mic doesn't need delaying to line up. The **Latency** setting picks the buffer size: use the lowest value that doesn't crackle.

| Backend    | Choices                                    | Default        |
|------------|--------------------------------------------|----------------|
| PipeWire   | 64 / 128 / 256 / 512 frames (1.3–10.7 ms)  | 128 (2.7 ms)   |
| PulseAudio | 10 / 20 / 30 / 50 ms                       | 20 ms          |

PulseAudio's loopback can't go as low as PipeWire. That is one good reason to prefer PipeWire where you have it.

## Compatibility

| System          | Sound server (default) | Python | NiceGUI | Status |
|-----------------|------------------------|--------|---------|--------|
| Pop!_OS 22.04   | PipeWire 1.0           | 3.10   | 3.x     | Developed and tested here |
| Ubuntu 20.04    | PulseAudio 13          | 3.8    | 2.x     | Tested in Docker (`./docker/test-ubuntu20.04.sh`) |

`requirements.txt` picks the right NiceGUI automatically (NiceGUI 3 needs Python ≥ 3.9).

### Ubuntu 20.04: PulseAudio or PipeWire?

The app works with 20.04's stock **PulseAudio**, so you don't need to install anything extra. If you want PipeWire's lower latency, you can install it from the community PPA. This replaces PulseAudio, so do it at your own risk:

```bash
sudo add-apt-repository ppa:pipewire-debian/pipewire-upstream
sudo add-apt-repository ppa:pipewire-debian/wireplumber-upstream
sudo apt update
sudo apt install pipewire pipewire-pulse pipewire-audio-client-libraries wireplumber
systemctl --user --now disable pulseaudio.service pulseaudio.socket
systemctl --user mask pulseaudio
systemctl --user --now enable pipewire pipewire-pulse wireplumber
# log out and back in; `pactl info` should then say "PulseAudio (on PipeWire x.y.z)"
```

To undo it: `systemctl --user unmask pulseaudio`, enable `pulseaudio.service`/`.socket` again, and disable the pipewire units.

## Files

```
app.py                 NiceGUI interface and the settings → engine apply loop
karaoke/engine.py      backend detection, PipeWireBackend, PulseBackend
karaoke/pw.py          pw-dump / pw-cli helpers
karaoke/pulse.py       pactl helpers
karaoke/settings.py    settings dataclass and presets
setup.sh / run.sh      create the venv / start the app
install-launcher.sh    add the app to the menu and dock
icon.svg               the dock icon
docker/test-ubuntu20.04.sh   headless smoke test on Ubuntu 20.04 + PulseAudio
venv/                  Python virtual environment (created by setup.sh)
```

## Troubleshooting

* **"GVerb reverb plugin missing":** run `sudo apt install swh-plugins`.
* **No sound from the mic:** check the right microphone is selected and not muted in system settings. On PipeWire, `pw-link -l | grep karaoke` shows the connections.
* **Crackling:** raise the latency one step.
* **PipeWire logs:** `~/.config/karaoke/pw-dry.log` and `pw-wet.log`.
