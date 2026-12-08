# wispr-assist

Wake-word activation and auto-submit for [Wispr Flow](https://wisprflow.ai) on Linux (Wayland, GNOME).
Say the wake word, dictate, stop talking: the text is dictated and, in the target app, submitted with Enter.
An unofficial helper; not affiliated with Wispr.

## How it works

1. **Idle:** listens for "hey jarvis" with [openWakeWord](https://github.com/dscripka/openWakeWord) (offline, on the
   machine; the model is openWakeWord's pre-trained one).
2. **Wake:** injects CapsLock through a virtual uinput keyboard, so Wispr starts dictating.
3. **Listening:** silence detection ends the dictation with another CapsLock.
4. **Submit:** when Wispr's `~/.config/Wispr Flow/flow.sqlite` changes (the dictation was inserted) and the focused
   window is the target app (default: OpenCode), it injects Return.

Key injection goes through `/dev/uinput`, so it works on Wayland and X11. The virtual device publishes a full keymap
under a real-looking name, because a device with only two keys is not treated as a keyboard by libinput/Chromium.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp wispr-assist.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user start wispr-assist          # stop: systemctl --user stop wispr-assist
journalctl --user -u wispr-assist -f         # log
systemctl --user enable wispr-assist         # start at login
```

The user needs write access to `/dev/uinput` (for example through a udev rule or the `input` group).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `WISPR_ASSIST_ENTER_TARGET` | `opencode` | text searched in the focused window's appId, title or wmClass |
| `WISPR_ASSIST_FORCE_ENTER` | (empty) | `1` = always press Enter (for testing) |
| `WISPR_ASSIST_WAKE_THRESHOLD` | `0.5` | wake-word sensitivity (0–1) |
| `WISPR_ASSIST_SILENCE_SEC` | `1.0` | seconds of silence that end the dictation |

## Notes

- Focus information on GNOME comes from Wispr Flow's own shell extension (Wispr Flow Window Bridge), active from
  the next login after Wispr installs it.
  Until then Enter is not sent (the safe default), unless `WISPR_ASSIST_FORCE_ENTER=1`.
- On PipeWire the wake-word detector and Wispr both get a microphone stream.
- A non-native "hey jarvis" pronunciation can be handled with a lower threshold (for example 0.35) or a custom model.

## Licence

MIT, see [LICENSE](LICENSE).
