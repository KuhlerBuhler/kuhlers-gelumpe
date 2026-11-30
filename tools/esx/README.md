# ESX-1

Werkzeuge für die Korg Electribe ESX-1: `emu/` ist der Emulator, mit dem SH-3-Kern und der Maschine um ihn
(Chip, Display, Tasten, NAND), `patch/` hat den Assembler für Firmware-Patches. Beides braucht Python 3.10 oder
neuer und für den Kern einen C-Compiler, sonst nur die Standardbibliothek. Keine eingebauten Firmwaredaten, keine
Hardwareverbindung.

```sh
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_sh3 test_ssfdc test_nand test_lcd test_fat12 test_sh7709s test_startmodes test_panel
ESX_FW_DIR=/pfad tools/emu/.venv/bin/python tools/esx/emu/machine.py --seconds 3   # die eigene Firmware starten
ESX_FW_DIR=/pfad tools/emu/.venv/bin/python tools/esx/emu/startmodes.py            # jeden Startweg, Bericht als JSON
tools/emu/.venv/bin/python tools/esx/emu/fat12.py new karte.nand DATEI...           # ein Karten-Abbild
cd tools/esx/patch && ../../emu/.venv/bin/python -m unittest test_sh
```

Aufbau, Kern, Assembler, Maschine, Tests und Grenzen stehen in [docs/esx-emulator.md](../../docs/esx-emulator.md).

Dieser Ordner steht als Ganzes unter GPL-2.0-only, siehe [LICENSE](LICENSE) und [NOTICE](../../NOTICE).
