# ESX-1

Werkzeuge für die Korg Electribe ESX-1: `emu/` ist der Emulator, mit dem SH-3-Kern und der Maschine um ihn
(Chip, Display, Tasten, NAND, Karte), dem Profil der Firmware, dem Prüflauf, der Prüfung vor dem Export (`check.py`) und
dem Dienst für die Seite (`server.py`), `patch/` hat den Assembler für Firmware-Patches (`sh.py`), ihre RAM-Einträge
(`ramdecl.py`) und den Notschalter (`kill_switch.py`). Beides braucht Python 3.10 oder neuer und für den Kern einen C-Compiler, sonst nur die
Standardbibliothek und vier Bausteine aus `tools/emu`: `lifetime.py`, `parallel.py`, `flashstore.py` (die
NAND-Datei) und `cachefiles.py` (die Dateien der Boot-Snapshots, `bootcache.py`), mit dem, was `parallel.py` dort lädt
(`fat32.py`, `taskcache.py`, ungenutzt). Keine eingebauten Firmwaredaten, keine Hardwareverbindung.

```sh
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_sh3 test_ssfdc test_nand test_lcd test_fat12 test_cardstore test_firmware test_sh7709s test_startmodes test_runner test_panel test_timer test_media test_snapshot test_bootcache
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad --seconds 3      # die eigene Firmware starten, Bericht als JSON
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad --nand-dir --sm-dir   # mit NAND-Datei und Kartenordner unter ~/.gelumpe
tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /pfad               # jeden Startweg, Bericht als JSON
tools/emu/.venv/bin/python tools/esx/emu/runner.py --fw-dir /pfad                   # der Prüflauf
tools/emu/.venv/bin/python tools/esx/emu/firmware.py /pfad                          # das Profil der Firmware
tools/emu/.venv/bin/python tools/esx/emu/fat12.py new karte.nand DATEI...           # ein Karten-Abbild
cd tools/esx/patch && ../../emu/.venv/bin/python -m unittest test_sh
```

Aufbau, Kern, Assembler, Firmware, Maschine, Tests und Grenzen stehen in [docs/esx-emulator.md](../../docs/esx-emulator.md).

Dieser Ordner steht als Ganzes unter GPL-2.0-only, siehe [LICENSE](LICENSE) und [NOTICE](../../NOTICE).
