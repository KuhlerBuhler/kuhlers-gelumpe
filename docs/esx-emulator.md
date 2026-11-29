# ESX-1-Emulator

Ein Emulator für die Korg Electribe [ESX-1](glossary.md#esx-1). Er soll Korgs eigene Firmware der ESX-1
(Bootloader, OS und DSP-Programm, drei Dateien) ohne Gerät ausführen, so wie der [Emulator](emulator.md) es
für die Electribe 2 tut. Code und Werkzeuge liegen in `tools/esx/`.

**Stand:** Der Prozessorkern und der Assembler sind gebaut und getestet. Die Peripherie der ESX-1 ist noch
nicht nachgebildet, eine Firmware startet damit noch nicht (siehe [Grenzen](#grenzen)).

## Aufbau

Die ESX-1 hat ihre eigenen Ordner, in derselben Form wie die Werkzeuge der Electribe 2:

| Pfad | Inhalt | Gegenstück bei der Electribe 2 |
|---|---|---|
| `tools/esx/emu/` | der SH-3-Kern (`sh3.c`), seine Python-Anbindung (`sh3.py`), der Bauhelfer (`native.py`), Tests | `tools/emu/` |
| `tools/esx/patch/` | der Assembler `sh.py` für Firmware-Patches, Tests | `tools/patch/` mit `arm.py` |
| `test/esx-emu.test.mjs` | bindet die Python-Tests an `npm test` an | `test/emu-service.test.mjs` |

Die Firmware-Dateien (`*.BFS`, `*.BSS`, `*.BDS`) liegen nie im Repository: `.gitignore` hält sie heraus,
und der Korg-Daten-Wächter (`tools/korg-guard.mjs`) lehnt sie an Name und Dateikopf ab.

## Der SH-3-Kern

Die ESX-1 rechnet mit einem Hitachi SH7709S, einem [SH-3](glossary.md#sh-3) in Big Endian ohne FPU.
[Unicorn](glossary.md#unicorn) kennt keinen SH-3, darum hat der Emulator einen eigenen Interpreter in C. Er kennt
den Prozessor und nichts von der ESX-1:

- Speicher, den der Kern selbst liest und schreibt (Flash, SDRAM), gibt der Aufrufer als Puffer an einer
  physischen Adresse herein. Jeder andere Zugriff, auch auf die Register auf dem Chip, geht an einen Rückruf in
  Python. Nur TRA, EXPEVT und INTEVT (`0xFFFFFFD0`, `0xFFFFFFD4`, `0xFFFFFFD8`) hält der Kern selbst, weil
  Ausnahmen sie schreiben.
- Die MMU ist aus: P0 bis P3 zeigen auf dieselbe 29 Bit breite physische Adresse, P4 sind Register.
- Ausnahmen (Adressfehler, ungültiger Befehl, `trapa`) und Interrupts nimmt der Kern wie die CPU: SPC und SSR
  sichern, privilegierter Modus, Bank 1, BL gesetzt, IMASK bleibt. Ein Interrupt kommt über `irq_level` und
  `irq_intevt` herein; welcher Baustein ihn meldet, entscheidet das Modell in Python. Mit `stop_on` hält der
  Kern bei einem Fehler an, statt den Handler der Firmware anzuspringen.
- Ein Lauf endet nach einer Zahl von Befehlen, an einer Ausstiegsadresse, bei `sleep`, bei einem Fehler oder
  wenn der Rückruf ihn beendet. Der Kern zählt Befehle, Verzögerungsslots mitgezählt. Ein Zeitmodell gehört in
  die Maschine, nicht in den Kern.
- Die Register liegen als ctypes-Struktur über dem Speicher des Kerns, Lesen und Schreiben kostet keinen Aufruf.
  Die letzten 256 Befehlsadressen hält ein Ringpuffer (`Core.trace()`).

Eine Regel nimmt der Kern aus der Firmware: Ein PC-relativer Ladebefehl in einem
[Verzögerungsslot](glossary.md#delay-slot) rechnet von der Adresse des Slot-Befehls aus, wie außerhalb eines
Slots (hergeleitet, [SH-3-Kern der ESX-1](messungen/2026-11-29-esx-sh3-kern.md)).

### Bauen

`native.py` baut `sh3.c` beim ersten Gebrauch und legt die Bibliothek im temporären Ordner ab, benannt nach
Quelle und Rechner; eine geänderte Quelle wird neu gebaut. Der Compiler ist `CC`, wenn gesetzt, sonst `cc` unter
Linux und macOS. Unter Windows ist es `cl` aus dem PATH, sonst das neueste Visual Studio mit den C++-Werkzeugen
(gefunden über `vswhere`), sonst `gcc`. Weitere Abhängigkeiten gibt es nicht, Python 3.10 oder neuer genügt.

```python
import sh3
core = sh3.Core(mmio)                 # mmio(addr, value, size, write) liefert den Wert eines Lesezugriffs
ram = core.map(0x0C000000, 32 << 20)  # das SDRAM der ESX-1
core.reset()                          # PC 0xA0000000, privilegiert, Bank 1, BL gesetzt
stop = core.run(1_000_000)            # einer der sh3.STOP_*-Werte
```

## Der Assembler

`tools/esx/patch/sh.py` übersetzt SH-3-Code in der Schreibweise von GNU as, so wie Capstone ihn ausgibt. Er ist
das Gegenstück zu `arm.py`, kennt dieselben Direktiven (`.org`, `.equ`, `.long`, `.byte`, `.ascii`, `.asciz`,
`.space`, `.align n` auf n Byte, `.pool`) und `mov.l =wert,rn` mit Literal-Pool. `.word` ist wie bei GNU as
für SH 16 Bit breit. Kommentare beginnen mit `!` oder `;`. Was der SH-3 nicht kann, etwa `mov.l r2,@(4,gbr)`
(mit GBR bewegt nur R0), lehnt er mit Zeilennummer ab.

```python
from sh import assemble
code = assemble("mov.l =0x0C002CDE,r2\njsr @r2\nnop", origin=0x0C0B0000)
code.bytes                             # die Befehle, dann der Literal-Pool
```

## Tests

```sh
npm test                                          # auch tools/esx, über test/esx-emu.test.mjs
cd tools/esx/emu && python -m unittest test_sh3   # der Kern
cd tools/esx/patch && python -m unittest test_sh  # der Assembler
```

Die Tests brauchen keine Firmware, ihre Programme übersetzt der Assembler. Sie prüfen jede Befehlsgruppe gegen
das Handbuch: Flags, Division mit `div1`, MAC mit Sättigung, Bänke, Ausnahmen, Interrupts, Verzögerungsslots
und den Weg zum Rückruf. Ein Test vergleicht über alle 65536 Opcodes, welche Befehle der Kern ausführt und welche
der Assembler erzeugen kann; die beiden Dekoder sind getrennt geschrieben. Ist Capstone installiert, gleicht ein
weiterer Test jede Befehlsform des Assemblers mit Capstone ab.

Ohne C-Compiler überspringt `npm test` die Kern-Tests auf dem eigenen Rechner. In der CI (`CI=true`) ist ein
fehlender Compiler ein Fehler.

<a id="grenzen"></a>

## Grenzen

- **Keine Maschine.** Die Peripherie der ESX-1 ist nicht nachgebildet: Takt und Zeitgeber, Interrupt-Controller,
  Ports, serielle Schnittstelle, Zeichen-Display, Tasten, NAND-Speicher, SmartMedia-Karte und DSP. Ohne sie
  startet der Kern Korgs Firmware nicht.
- **Keine MMU und kein Cache.** Schreibt die Firmware die MMU an, merkt der Kern das nicht; der Cache ist für ihn
  immer kohärent.
- **Keine Zeit.** Der Kern zählt Befehle, keine Takte. Ein genommener Sprung kostet dasselbe wie ein Befehl ohne
  Sprung.
- **Am Gerät nicht geprüft.** Die Semantik folgt Hitachis Programmierhandbuch des SH-3. Die Sättigung von `mac.w`
  und `mac.l` bei gesetztem S-Bit und einige Fälle der Befehle mit Registerbänken sind an keinem Gerät gemessen.

## Lizenz

`tools/esx/` steht als Ganzes unter GPL-2.0-only, siehe [tools/esx/LICENSE](../tools/esx/LICENSE) und
[NOTICE](../NOTICE). Der Assembler gehört dazu, weil die Tests des Emulators ihn laden.
