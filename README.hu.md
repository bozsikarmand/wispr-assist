[English](README.md) · **Magyar**

# wispr-assist

Ébresztőszavas indítás és automatikus elküldés a [Wispr Flow](https://wisprflow.ai)-hoz Linuxon (Wayland, GNOME). Kimondod az ébresztőszót, diktálsz, elhallgatsz: a Wispr beilleszti a szöveget, és ha a fókuszban lévő ablak a célalkalmazás, a wispr-assist Enterrel elküldi.

Nem hivatalos segédprogram, a Wisprhez nincs köze.

## Állapot

Aktív, személyes eszköz (2026). Egyetlen Python-szkript; automatizált tesztek és CI nincsenek.

## Működés

A `wispr_assist.py` egy állapotgép:

1. **Várakozás**: az [openWakeWord](https://github.com/dscripka/openWakeWord) az alapértelmezett mikrofonon figyeli a „hey jarvis” szót, offline, az openWakeWord előre betanított `hey_jarvis_v0.1` modelljével. Észleléshez az utolsó három 80 ms-os keretből kettőnek a küszöb felett kell lennie.
2. **Ébredés**: a wispr-assist egy virtuális billentyűzeten lenyomja a CapsLockot, így a Wispr elkezdi a diktálást (feltételezés, hogy a Wispr push-to-talk billentyűje a CapsLock).
3. **Hallgatás**: energiaalapú csendérzékelő figyeli a mikrofont. Az ébresztőszó utáni első néhány másodpercben nem állítja le a diktálást; utána a beállított ideig tartó csend egy újabb CapsLockkal lezárja.
4. **Átírás**: megvárja, hogy megváltozzon a vágólap (`wl-paste`-tel olvassa), vagyis hogy a Wispr beillessze a szöveget, vagy hogy lejárjon az időkorlát.
5. **Elküldés**: ha a fókuszban lévő ablak illeszkedik valamelyik célra, Entert nyom, majd visszatér a várakozáshoz. A következő 1,5 másodpercben érkező ébresztőszót figyelmen kívül hagyja.

Döntések és indokaik:

- **A billentyűket a `/dev/uinput`-on keresztül küldi**, így Waylanden és X11-en is működik.
- **A virtuális billentyűzet teljes billentyűkiosztást és billentyűzetszerű nevet hirdet.** A csak két billentyűs eszközt a libinput/Chromium nem sorolja a billentyűzetek közé, ezért a Wispr figyelmen kívül hagyta.
- **Induláskor a Wispr Flow egyszer újraindulhat.** A Wispr segédfolyamata csak a saját indulásakor veszi számba a billentyűzeteket, ezért a virtuális billentyűzet létrejötte után kell elindulnia. Ha a segédfolyamat nem figyeli az eszközt, a wispr-assist leállítja a Wispr Flow-t, és `wispr-flow --hidden` paranccsal újraindítja, legfeljebb percenként egyszer. A `WISPR_ASSIST_MANAGE_WISPR=0` ezt kikapcsolja.
- **Entert csak akkor küld, ha a fókuszban lévő ablak ismert és illeszkedik.** A fókuszadat a Wispr Flow saját GNOME Shell-bővítményétől (Wispr Flow Window Bridge) érkezik D-Buson. Nélküle nincs Enter, hacsak nem `WISPR_ASSIST_FORCE_ENTER=1`.

## Követelmények

- Linux, GNOME Waylanden, telepített Wispr Flow, a Wispr diktálóbillentyűje a CapsLock
- Python 3 a `requirements.txt` csomagjaival (numpy, SoundCard, python-uinput, openwakeword, onnxruntime)
- `wl-paste` (wl-clipboard) és `gdbus`
- Írási jog a `/dev/uinput`-hoz a felhasználónak (például udev-szabállyal vagy az `input` csoporttal)

## Telepítés

```bash
git clone https://github.com/bozsikarmand/wispr-assist ~/Projects/wispr-assist && cd ~/Projects/wispr-assist
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p ~/.config/systemd/user
cp wispr-assist.service ~/.config/systemd/user/ && systemctl --user daemon-reload
systemctl --user start wispr-assist          # leállítás: systemctl --user stop wispr-assist
journalctl --user -u wispr-assist -f         # napló
systemctl --user enable wispr-assist         # indítás bejelentkezéskor
```

A systemd-egység a `~/Projects/wispr-assist` helyen várja a tárolót; ha máshol van, a `wispr-assist.service` útvonalait módosítani kell. Előtérben futtatás: `.venv/bin/python wispr_assist.py`.

## Beállítások

Környezeti változók (a szolgáltatáshoz `Environment=` sorokkal adhatók meg az egységfájlban):

| Változó | Alapérték | Jelentés |
|---|---|---|
| `WISPR_ASSIST_ENTER_TARGET` | `opencode,oc \|` | vesszővel elválasztott részszövegek, amelyeket kis- és nagybetűtől függetlenül keres a fókuszban lévő ablak appId, title és wmClass mezőjében |
| `WISPR_ASSIST_FORCE_ENTER` | (üres) | `1` = mindig nyomjon Entert (teszteléshez) |
| `WISPR_ASSIST_WAKE_THRESHOLD` | `0.02` | az ébresztőszó pontszámküszöbe (0–1) |
| `WISPR_ASSIST_SILENCE_SEC` | `1.8` | ennyi másodperc csend zárja le a diktálást |
| `WISPR_ASSIST_MIN_DICTATION_SEC` | `3.5` | az ébresztőszó utáni másodpercek, amelyek alatt a csend nem zárja le a diktálást |
| `WISPR_ASSIST_TRANSCRIBE_TIMEOUT` | `8` | ennyi másodpercig vár a beillesztett szövegre, mielőtt mégis megpróbálja az Entert |
| `WISPR_ASSIST_PASTE_SETTLE_SEC` | `0.6` | várakozás a beillesztés észlelése és az Enter között |
| `WISPR_ASSIST_MANAGE_WISPR` | `1` | `0` = soha ne indítsa újra a Wispr Flow-t |
| `WISPR_ASSIST_DEBUG` | (üres) | `1` = másodpercenként naplózza a legmagasabb ébresztőszó-pontszámot és hangszintet |

Az alapértelmezett célok az OpenCode asztali alkalmazásra és arra a terminálablakra illeszkednek, amelynek címében szerepel az „OC |”.

## Megjegyzések

- A Wispr Flow Window Bridge bővítmény a Wispr általi telepítése utáni következő bejelentkezéstől aktív.
- PipeWire alatt az ébresztőszó-figyelő és a Wispr egyszerre használhatja a mikrofont.
- Ha a „hey jarvis” felismerése nem megbízható, a `WISPR_ASSIST_DEBUG=1` megmutatja a pontszámokat, ami alapján a küszöb hangolható.

## Könyvtárszerkezet

```
wispr_assist.py         a teljes program
requirements.txt        Python-függőségek
wispr-assist.service    systemd felhasználói egység
```

## Licenc

MIT, lásd [LICENSE](LICENSE).

## Szerző

Bozsik Armand Viktor
