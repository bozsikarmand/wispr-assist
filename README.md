**English** · [Magyar](README.hu.md)

# wispr-assist

Wake-word activation and auto-submit for [Wispr Flow](https://wisprflow.ai) on Linux (Wayland, GNOME). Say the wake word, dictate, stop talking: Wispr inserts the text and, if the focused window is the target app, wispr-assist submits it with Enter.

It is an unofficial helper and is not affiliated with Wispr.

## Status

Active personal tool (2026). A single Python script; there are no automated tests and no CI.

## How it works

A state machine in `wispr_assist.py`:

1. **Idle**: [openWakeWord](https://github.com/dscripka/openWakeWord) listens for "hey jarvis" on the default microphone, offline, with openWakeWord's pre-trained `hey_jarvis_v0.1` model. A detection needs two of the last three 80 ms frames above the threshold.
2. **Wake**: wispr-assist presses CapsLock on a virtual keyboard, so Wispr starts dictating (CapsLock is assumed to be Wispr's push-to-talk key).
3. **Listening**: an energy-based silence detector watches the microphone. It does not stop during the first few seconds after the wake word; after that, a set period of silence ends the dictation with another CapsLock.
4. **Transcribing**: it waits until the clipboard changes (read with `wl-paste`), which means Wispr has inserted the text, or until a timeout.
5. **Submit**: if the focused window matches a target, it presses Enter, then returns to idle. Wake words in the next 1.5 seconds are ignored.

Decisions and reasons:

- **Keys are injected through `/dev/uinput`**, so injection works on Wayland as well as X11.
- **The virtual keyboard publishes a full keymap under a keyboard-like name.** A device with only two keys is not classified as a keyboard by libinput/Chromium, so Wispr ignored it.
- **Wispr Flow may be restarted once at start-up.** Wispr's helper process enumerates keyboards only when it starts, so it must start after the virtual keyboard exists. If the helper does not watch the device, wispr-assist stops Wispr Flow and starts it again with `wispr-flow --hidden`, at most once a minute. `WISPR_ASSIST_MANAGE_WISPR=0` turns this off.
- **Enter is sent only when the focused window is known and matches.** The focus information comes from Wispr Flow's own GNOME Shell extension (Wispr Flow Window Bridge) over D-Bus. Without it no Enter is sent, unless `WISPR_ASSIST_FORCE_ENTER=1`.

## Requirements

- Linux with GNOME on Wayland, Wispr Flow installed, CapsLock as Wispr's dictation key
- Python 3 with the packages in `requirements.txt` (numpy, SoundCard, python-uinput, openwakeword, onnxruntime)
- `wl-paste` (wl-clipboard) and `gdbus`
- Write access to `/dev/uinput` for the user (for example through a udev rule or the `input` group)

## Setup

```bash
git clone https://github.com/bozsikarmand/wispr-assist ~/Projects/wispr-assist && cd ~/Projects/wispr-assist
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p ~/.config/systemd/user
cp wispr-assist.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user start wispr-assist          # stop: systemctl --user stop wispr-assist
journalctl --user -u wispr-assist -f         # log
systemctl --user enable wispr-assist         # start at login
```

The systemd unit expects the repository in `~/Projects/wispr-assist`; adjust the paths in `wispr-assist.service` if it is elsewhere. To run in the foreground: `.venv/bin/python wispr_assist.py`.

## Settings

Environment variables (for the service, add `Environment=` lines to the unit):

| Variable | Default | Meaning |
|---|---|---|
| `WISPR_ASSIST_ENTER_TARGET` | `opencode,oc \|` | comma-separated substrings, matched case-insensitively against the focused window's appId, title and wmClass |
| `WISPR_ASSIST_FORCE_ENTER` | (empty) | `1` = always press Enter (for testing) |
| `WISPR_ASSIST_WAKE_THRESHOLD` | `0.02` | wake-word score threshold (0–1) |
| `WISPR_ASSIST_SILENCE_SEC` | `1.8` | seconds of silence that end the dictation |
| `WISPR_ASSIST_MIN_DICTATION_SEC` | `3.5` | seconds after the wake word during which silence does not end the dictation |
| `WISPR_ASSIST_TRANSCRIBE_TIMEOUT` | `8` | seconds to wait for the inserted text before trying Enter anyway |
| `WISPR_ASSIST_PASTE_SETTLE_SEC` | `0.6` | wait between detecting the inserted text and pressing Enter |
| `WISPR_ASSIST_MANAGE_WISPR` | `1` | `0` = never restart Wispr Flow |
| `WISPR_ASSIST_DEBUG` | (empty) | `1` = log the highest wake-word score and audio level every second |

The default targets match the OpenCode desktop app and a terminal window whose title contains "OC |".

## Notes

- The Wispr Flow Window Bridge extension becomes active from the next login after Wispr installs it.
- On PipeWire the wake-word detector and Wispr can both use the microphone at the same time.
- If "hey jarvis" is not detected reliably, `WISPR_ASSIST_DEBUG=1` shows the scores, so the threshold can be tuned.

## Layout

```
wispr_assist.py         the whole program
requirements.txt        Python dependencies
wispr-assist.service    systemd user unit
```

## Licence

MIT, see [LICENSE](LICENSE).

## Author

Armand Viktor Bozsik
