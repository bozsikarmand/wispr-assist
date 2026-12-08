#!/usr/bin/env python3
"""wispr-assist – wake-word activation + auto-submit for Wispr Flow (Linux/Wayland).

Flow:
  IDLE:      openWakeWord listens for "hey jarvis" on the mic
  WAKE:      -> inject CapsLock (Wispr push-to-talk starts) -> LISTENING
  LISTENING: energy-VAD watches for end of speech -> inject CapsLock (stop) -> BACKOFF
  BACKOFF:   wait for Wispr to commit the dictation (flow.sqlite mtime change),
             then, if the focused window matches the OpenCode target, inject Return
  -> IDLE

Config via env:
  WISPR_ASSIST_ENTER_TARGET   substring matched (case-insens.) against focused
                              window appId/title/wmClass; Enter only on match
  WISPR_ASSIST_FORCE_ENTER=1  always send Enter after dictation (testing)
  WISPR_ASSIST_MIC            sounddevice input device (default: system default)
  WISPR_ASSIST_WAKE_THRESHOLD detection score 0..1 (default 0.5)
  WISPR_ASSIST_SILENCE_SEC    silence seconds that end dictation (default 1.0)
"""

import os
import sys
import time
import json
import glob
import queue
import signal
import logging
import subprocess
import threading

import numpy as np
import soundcard as sc
import uinput

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("wispr-assist")

WISPR_DIR = os.path.expanduser("~/.config/Wispr Flow")
SQLITE = os.path.join(WISPR_DIR, "flow.sqlite")

# több cél is megadható vesszővel; a fókuszált ablak appId/title/wmClass-ében
# bármelyik előfordulása Entert eredményez (opencode asztali app vagy Ptyxis "OC" cím)
ENTER_TARGETS = [t.strip().lower()
                 for t in os.environ.get(
                     "WISPR_ASSIST_ENTER_TARGET", "opencode,oc |").split(",")
                 if t.strip()]
FORCE_ENTER = os.environ.get("WISPR_ASSIST_FORCE_ENTER", "") == "1"
MIC = os.environ.get("WISPR_ASSIST_MIC")
WAKE_THRESHOLD = float(os.environ.get("WISPR_ASSIST_WAKE_THRESHOLD", "0.02"))
SILENCE_SEC = float(os.environ.get("WISPR_ASSIST_SILENCE_SEC", "1.8"))
MIN_DICTATION_SEC = float(os.environ.get("WISPR_ASSIST_MIN_DICTATION_SEC", "3.5"))
PASTE_SETTLE_SEC = float(os.environ.get("WISPR_ASSIST_PASTE_SETTLE_SEC", "0.6"))
TRANSCRIBE_TIMEOUT = float(os.environ.get("WISPR_ASSIST_TRANSCRIBE_TIMEOUT", "8"))


def get_clipboard():
    try:
        return subprocess.run(["wl-paste", "-n", "--no-newline"],
                              capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return None
SAMPLE_RATE = 16000
FRAME_MS = 80

# Audio level (16-bit PCM RMS, 0..1) under which we consider the mic silent.
SILENCE_RMS = 0.008
DEBUG = os.environ.get("WISPR_ASSIST_DEBUG", "") == "1"
MANAGE_WISPR = os.environ.get("WISPR_ASSIST_MANAGE_WISPR", "1") == "1"
DEVICE_NAME = "wispr-assist keyboard"


def _our_event_node():
    for name_file in glob.glob("/sys/class/input/event*/device/name"):
        try:
            if open(name_file).read().strip() == DEVICE_NAME:
                return "/dev/input/" + name_file.split("/")[4]
        except OSError:
            continue
    return None


def _helper_watches(node):
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if "wispr-flow-linu" not in open(f"/proc/{pid}/comm").read():
                continue
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    if os.readlink(f"/proc/{pid}/fd/{fd}") == node:
                        return True
                except OSError:
                    pass
        except OSError:
            continue
    return False


def _wispr_main_pids():
    pids = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if "/usr/lib/wispr-flow/wispr-flow" in open(f"/proc/{pid}/cmdline").read():
                pids.append(int(pid))
        except OSError:
            continue
    return pids


def ensure_wispr_watches(node, timeout=60):
    """The Wispr helper only enumerates keyboards at startup, so our virtual
    keyboard must exist before it starts. If the helper isn't watching our
    device yet, restart Wispr Flow once and wait for it. Rate-limited: at
    most one Wispr restart per minute (avoids crash-loops)."""
    if _helper_watches(node):
        log.info("helper már figyeli az eszközt: %s", node)
        return True
    if not MANAGE_WISPR:
        log.warning("helper NEM figyeli az eszközt, és a Wispr-kezelés ki van kapcsolva")
        return False
    last = getattr(ensure_wispr_watches, "_last", 0)
    if time.monotonic() - last < 60:
        log.warning("Wispr-újraindítás kihagyva (rate-limit) – helper nem figyeli az eszközt")
        return False
    ensure_wispr_watches._last = time.monotonic()
    log.info("helper nem figyeli az eszközt – Wispr Flow újraindítás...")
    for pid in _wispr_main_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(30):
        if not _wispr_main_pids():
            break
        time.sleep(0.5)
    subprocess.Popen(["wispr-flow", "--hidden"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if _helper_watches(node):
            log.info("helper most már figyeli: %s", node)
            return True
        time.sleep(1)
    log.error("a helper még mindig nem figyeli az eszközt")
    return False


class Keys:
    """uinput-based key injection (works on Wayland and X11).

    A device with only 2 keys is not classified as a keyboard, so Wispr
    (via libinput/Chromium) ignored its events. We publish a full keymap
    with a proper name so it looks like a real keyboard.
    """

    def __init__(self):
        key_events = [
            uinput.KEY_ESC, uinput.KEY_F1, uinput.KEY_F2, uinput.KEY_F3,
            uinput.KEY_F4, uinput.KEY_F5, uinput.KEY_F6, uinput.KEY_F7,
            uinput.KEY_F8, uinput.KEY_F9, uinput.KEY_F10, uinput.KEY_F11,
            uinput.KEY_F12, uinput.KEY_SYSRQ, uinput.KEY_SCROLLLOCK,
            uinput.KEY_PAUSE, uinput.KEY_GRAVE, uinput.KEY_1, uinput.KEY_2,
            uinput.KEY_3, uinput.KEY_4, uinput.KEY_5, uinput.KEY_6,
            uinput.KEY_7, uinput.KEY_8, uinput.KEY_9, uinput.KEY_0,
            uinput.KEY_MINUS, uinput.KEY_EQUAL, uinput.KEY_BACKSPACE,
            uinput.KEY_TAB, uinput.KEY_Q, uinput.KEY_W, uinput.KEY_E,
            uinput.KEY_R, uinput.KEY_T, uinput.KEY_Y, uinput.KEY_U,
            uinput.KEY_I, uinput.KEY_O, uinput.KEY_P, uinput.KEY_LEFTBRACE,
            uinput.KEY_RIGHTBRACE, uinput.KEY_BACKSLASH, uinput.KEY_CAPSLOCK,
            uinput.KEY_A, uinput.KEY_S, uinput.KEY_D, uinput.KEY_F,
            uinput.KEY_G, uinput.KEY_H, uinput.KEY_J, uinput.KEY_K,
            uinput.KEY_L, uinput.KEY_SEMICOLON, uinput.KEY_APOSTROPHE,
            uinput.KEY_ENTER, uinput.KEY_LEFTSHIFT, uinput.KEY_Z, uinput.KEY_X,
            uinput.KEY_C, uinput.KEY_V, uinput.KEY_B, uinput.KEY_N,
            uinput.KEY_M, uinput.KEY_COMMA, uinput.KEY_DOT, uinput.KEY_SLASH,
            uinput.KEY_RIGHTSHIFT, uinput.KEY_LEFTCTRL, uinput.KEY_LEFTMETA,
            uinput.KEY_LEFTALT, uinput.KEY_SPACE, uinput.KEY_RIGHTALT,
            uinput.KEY_RIGHTMETA, uinput.KEY_COMPOSE, uinput.KEY_RIGHTCTRL,
            uinput.KEY_LEFT, uinput.KEY_RIGHT, uinput.KEY_UP, uinput.KEY_DOWN,
        ]
        self.dev = uinput.Device(
            key_events,
            name="wispr-assist keyboard",
            vendor=0x1, product=0x1,
        )
        time.sleep(0.3)  # allow uinput device registration to settle

    def tap(self, key):
        # key egy (ev_type, ev_code) tuple; tartott lenyomás (150 ms)
        self.dev.emit(key, 1)
        time.sleep(0.15)
        self.dev.emit(key, 0)
        log.info("key: %s", "CAPSLOCK" if key == uinput.KEY_CAPSLOCK else "ENTER")


def focused_window():
    """Return focused-window dict via the Wispr GNOME extension, or None."""
    try:
        out = subprocess.run(
            ["gdbus", "call", "--session",
             "--dest", "org.wispr.flow.WindowBridge",
             "--object-path", "/org/wispr/flow/WindowBridge",
             "--method", "org.wispr.flow.WindowBridge.GetFocusedWindow"],
            capture_output=True, text=True, timeout=2)
        if out.returncode != 0:
            return None
        # gdbus wraps the string: ('{...}',)
        raw = out.stdout.strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            return None
        return json.loads(raw[start:end + 1])
    except Exception:
        return None


def window_matches(win):
    if win is None:
        return False
    hay = " ".join(str(win.get(k, "")) for k in ("appId", "title", "wmClass")).lower()
    return any(t in hay for t in ENTER_TARGETS)


class WakeLoop(threading.Thread):
    """Feeds the mic to openWakeWord; reports detections via queue."""

    def __init__(self, events):
        super().__init__(daemon=True)
        self.events = events
        self.enabled = threading.Event()
        self.enabled.set()
        self._vad_armed = False
        self._quiet_since = None
        self._stop = False
        self.model = None
        self.stream = None

    def run(self):
        import openwakeword
        from openwakeword.model import Model
        log.info("loading wake-word model (hey_jarvis)...")
        models_dir = os.path.join(os.path.dirname(openwakeword.__file__),
                                  "resources", "models")
        self.model = Model(wakeword_model_paths=[
            os.path.join(models_dir, "hey_jarvis_v0.1.onnx")])
        self.model_name = "hey_jarvis_v0.1"
        log.info("model ready; listening (threshold=%.2f)", WAKE_THRESHOLD)

        block = int(SAMPLE_RATE * FRAME_MS / 1000)

        mic = sc.default_microphone()
        with mic.recorder(samplerate=SAMPLE_RATE, channels=1) as recorder:
            while not self._stop:
                frame = recorder.record(numframes=block)
                frame = np.asarray(frame, dtype=np.float32).reshape(-1)
                if not self.enabled.is_set():
                    if self._vad_armed:
                        self._vad_tick(frame)
                    continue
                # a modell int16 PCM-et vár – float→int16 skálázás nélkül csend lenne
                frame_i16 = (np.clip(frame, -1.0, 1.0) * 32767.0).astype(np.int16)
                prediction = self.model.predict(frame_i16)
                score = max(prediction.values()) if prediction else 0
                # türelem: 2 egymást követő kocka a küszöb felett = valós trigger
                self._score_hist = (getattr(self, "_score_hist", []) + [score])[-3:]
                hit = sum(1 for s in self._score_hist if s >= WAKE_THRESHOLD) >= 2
                if DEBUG:
                    self._debug_tick(frame, score)
                if hit:
                    self.events.put(("wake", None))
                    self.enabled.clear()          # hand the mic path to VAD
                    self._vad_armed = True
                    self._quiet_since = None
                    self._dict_start = time.monotonic()

    def _vad_tick(self, frame):
        rms = float(np.sqrt(np.mean(frame ** 2)))
        now = time.monotonic()
        if DEBUG:
            self._dbg_rms = max(getattr(self, "_dbg_rms", 0), rms)
        # türelmi idő a wake szó után: ne álljon le, mielőtt a kérés elkezdődne
        if now - getattr(self, "_dict_start", 0) < MIN_DICTATION_SEC:
            self._quiet_since = None
            return
        if rms < SILENCE_RMS:
            if self._quiet_since is None:
                self._quiet_since = now
            elif now - self._quiet_since >= SILENCE_SEC:
                self.events.put(("silence", None))
                self._vad_armed = False
        else:
            self._quiet_since = None

    def _debug_tick(self, frame, score):
        now = time.monotonic()
        self._dbg_max = max(getattr(self, "_dbg_max", 0), score)
        self._dbg_rms = max(getattr(self, "_dbg_rms", 0),
                            float(np.sqrt(np.mean(frame ** 2))))
        if now - getattr(self, "_dbg_at", 0) >= 1.0:
            self._dbg_at = now
            log.info("DBG max_score=%.3f rms=%.4f", self._dbg_max, self._dbg_rms)
            self._dbg_max = 0
            self._dbg_rms = 0

    def resume(self):
        self._vad_armed = False
        self.enabled.set()

    def stop(self):
        self._stop = True


class StateMachine:
    def __init__(self, keys=None):
        self.keys = keys if keys is not None else Keys()
        self.events = queue.Queue()
        self.state = "IDLE"
        self.cooldown_until = 0

    def run(self):
        wake = WakeLoop(self.events)
        wake.start()
        log.info("wispr-assist running. Enter targets: %r, force=%s",
                 ENTER_TARGETS, FORCE_ENTER)
        while True:
            try:
                ev, _ = self.events.get(timeout=0.15)
            except queue.Empty:
                ev = None
            now = time.monotonic()

            if ev == "wake":
                if now < self.cooldown_until:
                    wake.resume()
                    continue
                log.info("WAKE -> starting dictation")
                self.keys.tap(uinput.KEY_CAPSLOCK)
                self.state = "LISTENING"

            elif ev == "silence" and self.state == "LISTENING":
                log.info("silence -> stopping dictation")
                self.keys.tap(uinput.KEY_CAPSLOCK)
                self.state = "TRANSCRIBING"
                self._clip_at_stop = get_clipboard()
                self._stop_at = now

            elif self.state == "TRANSCRIBING":
                clip = get_clipboard()
                pasted = (clip is not None and clip != self._clip_at_stop
                          and clip.strip() != "")
                timed_out = now - self._stop_at >= TRANSCRIBE_TIMEOUT
                if pasted or timed_out:
                    if pasted:
                        log.info("beillesztes erzekelve (%d karakter)", len(clip))
                        time.sleep(PASTE_SETTLE_SEC)
                    else:
                        log.info("transzkripcios idotullepes – Enter mindenkepp")
                    self._maybe_enter()
                    self.state = "IDLE"
                    self.cooldown_until = time.monotonic() + 1.5
                    wake.resume()

    def _maybe_enter(self):
        if FORCE_ENTER:
            log.info("force-enter")
            self.keys.tap(uinput.KEY_ENTER)
            return
        win = focused_window()
        if win is None:
            log.info("no focus info (window bridge not loaded?) – skipping Enter")
            return
        log.info("focused: %s", {k: win.get(k) for k in ("appId", "title")})
        if window_matches(win):
            self.keys.tap(uinput.KEY_ENTER)
        else:
            log.info("focused window matches none of %r – no Enter", ENTER_TARGETS)


def main():
    keys = Keys()                       # create + hold the virtual keyboard
    time.sleep(1.0)
    node = _our_event_node()
    if node:
        ensure_wispr_watches(node)
    else:
        log.error("a virtuális eszköz nem található a /dev/input-ben")
    sm = StateMachine(keys=keys)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    sm.run()


if __name__ == "__main__":
    main()
