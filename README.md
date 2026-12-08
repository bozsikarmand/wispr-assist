# wispr-assist

Wake-word activation + auto-submit for Wispr Flow (Linux / Wayland / GNOME).

## Flow
- IDLE: "hey jarvis"-t figyel (openWakeWord, offline, helyi)
- WAKE: CapsLock-injektálás -> a Wispr elkezdi a diktálást
- LISTENING: csend-érzékelés (VAD) -> újabb CapsLock -> leállítás
- BACKOFF: `~/.config/Wispr Flow/flow.sqlite` módosul -> ha a fókuszban az OpenCode van, Return-injektálás

## Környezeti változók
| Változó | Alap | Jelentés |
|---|---|---|
| WISPR_ASSIST_ENTER_TARGET | opencode | a fókuszált ablak appId/title/wmClass-ében keresett szöveg |
| WISPR_ASSIST_FORCE_ENTER | (üres) | 1 = mindig Enter (teszt) |
| WISPR_ASSIST_WAKE_THRESHOLD | 0.5 | érzékenység (0-1) |
| WISPR_ASSIST_SILENCE_SEC | 1.0 | ennyi csend zárja a diktálást |

## Indítás / leállítás
    systemctl --user start wispr-assist
    systemctl --user stop wispr-assist
    journalctl --user -u wispr-assist -f      # log

## Automatikus indítás (ha bevált)
    systemctl --user enable wispr-assist

## Megjegyzések
- A GNOME-bővítmény (wispr-flow-window-bridge) a KÖVETKEZŐ bejelentkezéstől
  ad fókuszinfót; addig Enter nem megy (biztonságos), kivéve FORCE_ENTER=1.
- Mikrofon-megosztás: PipeWire-ön a wake-detektor és a Wispr is kap streamet.
- A "magyaros" Hey Jarvis kiejtést az érzékenység-csökkentéssel (pl. 0.35)
  vagy saját modellel lehet finomítani.
