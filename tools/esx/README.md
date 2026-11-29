# ESX-1

Werkzeuge für die Korg Electribe ESX-1: `emu/` ist der Emulator mit dem SH-3-Kern, `patch/` hat den
Assembler für Firmware-Patches. Beides braucht Python 3.10 oder neuer und für den Kern einen C-Compiler,
sonst nur die Standardbibliothek. Keine eingebauten Firmwaredaten, keine Hardwareverbindung.

```sh
cd tools/esx/emu && python -m unittest test_sh3
cd tools/esx/patch && python -m unittest test_sh
```

Aufbau, Kern, Assembler, Tests und Grenzen stehen in [docs/esx-emulator.md](../../docs/esx-emulator.md).

Dieser Ordner steht als Ganzes unter GPL-2.0-only, siehe [LICENSE](LICENSE) und [NOTICE](../../NOTICE).
