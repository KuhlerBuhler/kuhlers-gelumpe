# ESX-1: Die Taste des Notschalters

**gemessen im Emulator, offline.** Stand 2026-12-06. Gemessen im [ESX-1-Emulator](../esx-emulator.md) an eigenen Kopien
von Korgs [Firmware](../glossary.md#firmware) der [ESX-1](../glossary.md#esx-1) ([Bootloader](../glossary.md#bootloader)
1.01, OS 1.02, [DSP](../glossary.md#dsp)-Programm 1.02). Kein Gerät. Zeiten sind Gerätezeit des Emulators. Hier stehen
nur Adressen, Zahlen und Ergebnisse, kein Byte der Firmware.

Die Frage: Welche Taste kann der [Notschalter](../glossary.md#notschalter) der ESX-1 sein? Bei der Electribe 2 ist es
EXIT beim Einschalten, und ihre Firmware hält die gehaltenen Tasten selbst fest
([Notschalter](../patcher.md#notschalter)). Die ESX-1 hat keine EXIT-Taste, und ihr OS hält keine Taste vom
Einschalten fest. Die Taste muss also: im Bootloader keinen eigenen Startmodus wählen (Modus 0 wie ohne Taste, ohne den
Merker von SHIFT), und gehalten vom Einschalten bis über die Tasteninitialisierung des OS und dann losgelassen im OS
nichts tun. Ergebnis: STOP/CANCEL (Zeile 9, Spalte 3). Der [Patch](../glossary.md#patch), der daraus den Notschalter macht, ist
`tools/esx/patch/kill_switch.py` ([Patcher der ESX-1](../esx-patcher.md#notschalter)).

## Was das OS von den Tasten beim Einschalten weiß

**Offline:** Die Tasteninitialisierung `0x0C0CA89A`, die die Init-Folge über das Wort `0x0C0CB69C` ruft, wählt jede
der 16 Zeilen der Tastenmatrix an (Port J, `0xA4000130`), liest die Spalten (Port G, `0xA400012C`) und legt das Byte je
Zeile in der Tabelle `0x0C178694` ab (Bit 0 bis 4 die Spalten 0 bis 4, Bit 7 die Spalte 5, 0 heißt gedrückt). Was dort
steht, ist der Ruhezustand: Eine Taste, die dabei schon gehalten wird, gilt danach als nicht gedrückt. Sonst schreibt
nur der Bootloader etwas über die Tasten (den Merker von SHIFT, `0x0C01FBC4`).

## Jede Taste beim Einschalten

Je Taste ein Start mit `machine.py` von einer frischen Kopie eines NAND nach "All Init": die Taste gehalten vom
Einschalten bis 1,5 s, also über die Tasteninitialisierung hinaus, dann losgelassen, Ende bei 4,5 s; verglichen mit
demselben Start ohne Taste. Verglichen werden die Felder des Berichts: die Zeit der Hauptschleife (`booted_ms`), die Zahl
der Wechsel des Displays (`screens`), das Display am Ende (`lines`, `display_sha256`), die LEDs am Ende (`leds_on`), jede
MIDI-Nachricht hinaus (`midi_out`), die Schreibbefehle an das NAND (`nand_writes`) und die Asserts. Die 69 Tasten sind
die von `data/panel-esx.mjs` (`KEYS`, Zeile und Spalte).

```sh
# einmal: ein NAND nach "All Init" (WRITE und SOLO beim Einschalten, PLAY bestätigt)
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand allinit.nand \
    --keys 9,0+11,3@0 --keys @0.3 --keys 9,2@0.5 --keys @0.8 --seconds 5.2
# je Taste ZEILE,SPALTE auf einer frischen Kopie von allinit.nand; ohne Taste dasselbe ohne das erste --keys
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand kopie.nand \
    --keys ZEILE,SPALTE@0 --keys @1.5 --seconds 4.5
```

| Tasten | Hauptschleife | danach wie ohne Taste | Marker |
|---|---|---|---|
| ohne Taste | 739,3 ms; Schreibbefehle an das NAND keine | | gemessen im Emulator |
| 67 der 69 Tasten | 739,3 ms | ja, in jedem Feld | gemessen im Emulator |
| SHIFT (0,1) | 703,2 ms: Startmodus 0 mit dem Merker für das DSP-Programm von der Karte ([Start von Bootloader und OS](2026-11-29-esx-start.md#tasten-und-startmodi)) | nein, auch MIDI hinaus nicht | gemessen im Emulator |
| FX MOTION SEQ (11,0) | nie: `AllFl Ld` `Error`, das Display von Startmodus 18 (ebenda) | nein | gemessen im Emulator; dass es Modus 18 ist, hergeleitet aus dem Display; warum der Bootloader ihn wählt, ist **offen** |

Den Startmodus nennt `machine.py` nicht: Eine Taste, die einen anderen wählt, zeigt sich am Display und an der
Hauptschleife.

## STOP/CANCEL

STOP/CANCEL beendet auch sonst etwas (die Wiedergabe, das Blinken von WRITE; [Bedienfeld](2026-12-02-esx-front.md)),
gehört zu keinem Startmodus, und gehalten tut es beim Einschalten nichts:

| Was | Ergebnis | Marker |
|---|---|---|
| vom NAND nach "All Init" | Hauptschleife bei 739,3 ms, danach Display, LEDs, MIDI hinaus und NAND wie ohne Taste (oben) | gemessen im Emulator |
| von einem neuen NAND | Hauptschleife bei 2237,2 ms nach der Recovery, danach wie ohne Taste, 1312 Schreibbefehle an das NAND wie ohne Taste (`machine.py` wie oben mit `--nand neu.nand`, das es noch nicht gibt, losgelassen bei 2,7 s, Ende bei 5,7 s) | gemessen im Emulator |
| Startmodus | 0 (`bootmap.py`, Weg `kill_switch`; die Prüfung `kill_switch` von `check.py`); den Merker von SHIFT setzt sie nicht: Die Hauptschleife beginnt wie ohne Taste, nicht wie mit SHIFT | gemessen im Emulator |
| in der Tabelle der Tasteninitialisierung | Byte 9, Bit 3 ist 0, solange die Taste beim Einschalten gehalten wird (der Fall `killswitch:held` liest es durch den Notschalter) | gemessen im Emulator |

Gehalten werden muss sie, bis die Tasteninitialisierung gelaufen ist, kurz vor der Hauptschleife, also bis das Hauptbild
erscheint: im Emulator vom NAND nach "All Init" 0,74 s, von einem neuen NAND 2,24 s nach dem Einschalten. Mit einem
anderen NAND ist es nicht gemessen; am Gerät ist das **offen**.

## Der Notschalter mit dem Patch

`check.py` auf einer Kopie der eigenen `.BSS` mit `data/patches/kill-switch-esx.json`, mit den Fällen
`kill_switch_cases`:

| Prüfung | Ergebnis | Marker |
|---|---|---|
| alle Prüfungen von `check.CORE` und alle Startwege | bestanden | gemessen im Emulator |
| `kill_switch`: STOP/CANCEL gehalten | normaler Start bis zur Hauptschleife, das Wort des Notschalters ist 0 | gemessen im Emulator |
| `killswitch:armed`, `killswitch:held` | ohne Taste ist das Wort scharf, mit STOP/CANCEL 0; die Hauptschleife beginnt beide Male bei 2237,2 ms | gemessen im Emulator |
| `killswitch:release` | nach dem Loslassen bleibt das Wort 0, Display und MIDI wie ohne Taste | gemessen im Emulator |
| `killswitch:next_start` | der nächste Start vom selben NAND ohne Taste ist wieder scharf: nichts wird gespeichert | gemessen im Emulator |

## Offen

- Am Gerät ist nichts davon geprüft: ob STOP/CANCEL dort Zeile 9, Spalte 3 ist ([Bedienfeld](2026-12-02-esx-front.md)
  hat die Tasten im Emulator gemessen), wie lange sie dort gehalten werden muss, und dass der Notschalter auf dem Gerät
  die [Haken](../glossary.md#haken) abhält.
- Warum FX MOTION SEQ beim Einschalten Startmodus 18 wählt.
