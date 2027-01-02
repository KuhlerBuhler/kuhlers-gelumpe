# CUT und CUT BY: eine Part beendet andere (07.12.)

Im Emulator gemessen, nicht am Gerät. Firmwares: Hacktribe, Korgs rote und Korgs blaue 2.02, jeweils mit BLECHTRIBE.
Idee aus [#858](https://github.com/KuhlerBuhler/kuhlers-gelumpe/issues/858): eine geschlossene Hi-Hat soll die
offene abschneiden, auch wenn beide auf verschiedenen Parts liegen. Die Bedienung steht in [Das Menü BLECH](../plugins/blech-menu.md).

## Wo eine Note einer Part anfängt

**gemessen** (eigenes Messskript im Emulator, nicht im Repository): jede Note einer Part läuft durch dieselbe Funktion
`0xC005AD44` (blau `0xC00518A4`), Argumente Part, Quelle, Note, Velocity. Ein Step kommt aus dem SeqTask, ein Pad aus
dem CsTask, Gate Arp und MIDI-Noten ebenfalls aus dem SeqTask. Die Funktion legt eine Nachricht in die Warteschlange des
VoiceTask, der die Stimme erst danach öffnet.

## Wie eine Part beendet wird

**offline** gelesen, dann **gemessen**: `0xC00917F8` (blau `0xC007F928`) bekommt das Objekt einer Part
(`0xC009AF20`, blau `0xC0087B60`) und setzt in ihren Flags `0xC0` unter der IRQ-Sperre. Das ist derselbe Weg wie All Sound
Off (CC 120). Der VoiceTask fährt daraufhin den Pegel der Part mit einer Rampe auf 0 und schließt ihre Stimmen. Im DSP-Modell
kommt die Rampe gut 1 ms nach der Note der schneidenden Part, das Gate der geschnittenen Stimme schließt 2 bis 3 ms danach.

## Dieselbe Note auf demselben Step

**gemessen**: spielen die schneidende und die geschnittene Part auf demselben Step, klingt die Note der geschnittenen Part
trotzdem, egal welche Part zuerst kommt (Gates beider Parts bei 6 und 7 ms nach dem Step, auf blau bei 12 ms). Ihre eigene
Note kommt nach dem Setzen der Flags oder ihre Stimme startet nach der Rampe. Eine Part, die sich selbst schneiden würde,
wird übersprungen.

## Wo die Werte liegen

**gemessen** (dasselbe Messskript): Bytes 39 bis 47 jedes Part-Blocks im Pattern (`+0x800 + 0x330 * Part`) liest
die Firmware weder beim Spielen noch über Pads, Voice Assign, WRITE oder Patternwechsel. Sie bleiben über WRITE, einen
Patternwechsel, einen neuen Start aus dem geschriebenen Flash und einen SysEx-Pattern-Dump erhalten, auf rot und blau.
CUT liegt in Byte 46, CUT BY in Byte 47, 0 heißt OFF. Ein Byte über 16 (ein nie beschriebenes `0xFF`) gilt als OFF.

Copy Part kopiert die 0x330 Byte der Part samt beiden Werten (gemessen, rot und blau). Eine Funktion "Part initialisieren"
hat die Firmware nicht (siehe [Plugin API 33](2026-11-11-plugin-api33-samples.md#part-initialisieren)).

## Was gebaut ist

`tools/patch/script_cut.s` in der Plugin-Laufzeit, drei Haken: der Anfang von NOTE_ON (Kette `note-on`), EDIT rechts von
der letzten Seite des Part Menüs und EDIT links von STEP EDIT (Kette `menu-ring`). Die beiden Seiten sind Ebene 13 des
BLECH-Bildschirms mit dem Teilenummer-Widget der Firmware (`0xC008AA14`, blau `0xC007A2E8`). Der Code von `script_cut.s`
belegt 679 Byte in MORE3, dazu rund 200 Byte in `script_menu.s` (hergeleitet aus 41 Befehlen und den Literalen).

Die Fälle in `tools/emu/cut_groups_cases.py` laufen auf allen drei Firmwares grün: Step, Pad und Gate Arp schneiden, OFF
spielt wie die Firmware mit EXIT beim Einschalten, keine Part schneidet sich, eine andere Gruppe bleibt, dieselbe Note auf
demselben Step klingt in beiden Reihenfolgen, der Ring mit Seitenzähler, das Rad (OFF bis 16), der Wechsel der Part mit
ihrem Pad, WRITE und Neustart.

## Offen

- Am Gerät nicht geprüft: ob die Rampe hörbar knackt und wie schnell die offene Hi-Hat am echten DSP verstummt.
- Ob Korgs Werks-Patterns in Byte 46 und 47 etwas anderes als 0 tragen, ist nicht gelesen. Werte über 16 gelten als OFF,
  ein Wert von 1 bis 16 würde schneiden.
