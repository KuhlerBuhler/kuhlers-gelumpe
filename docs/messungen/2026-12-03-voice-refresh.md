# Ruhe-Takt: ein Part, dessen Werte stehen, wird nur bei jedem 8. Besuch aufgefrischt

Stand 2026-12-03. Aus der Firmware gelesen und im Emulator gemessen, nicht am Gerät. Gilt für die roten Builds
([Hacktribe](../glossary.md#hacktribe) und Korg 2.02). Patch: `tools/patch/voice_refresh.py`, im BLECH-Satz als
`voice-refresh`. Emulator-Zahlen vergleichen zwei Läufe miteinander, sie sind keine Gerätezahlen.

## Was die Firmware tut

Gelesen in 2.02 rot, auf beiden Builds dieselben Bytes:

- Die VoiceTask läuft mit 2 kHz ([Tasks der Firmware](../hintergrund/skript-laufzeit.md)). Ihr Reihum-Dienst `0xC0096EEC`
  geht die Parts durch. Die Flag-Tabelle `0xC06914F8` hat ein Halbwort je Part: `0x8000` klingt, `0x1000` Auffrischung
  fällig (setzt der Takt), `0x100` Release-Phase.
- Je Besuch eines klingenden Parts ruft der Dienst erst die Abfrage `0xC009BA04` (liest am [DSP](../glossary.md#dsp),
  welche Stimmen geendet haben, und gibt sie frei), dann die Auffrischung `0xC0096C88` (schickt die Werte des Parts über
  die Sende-Hülle `0xC0014CE8` an den DSP).
- Je Lauf frischt der Dienst höchstens 4 Parts auf (`mov r7, #4` bei `0xC0096EF4`). Der Vorrang-Dienst `0xC0096FB4`
  frischt Parts mit gesetztem Vorrang-Byte (Part-Objekt `+0x89`) sofort auf, ohne Grenze.

Gemessen im Emulator: ein einzelner klingender Part, an dem sich nichts ändert, bekommt 2000 Abfragen und 1997
Auffrischungen je Sekunde. Jede schickt fünf Befehle (`0x00`, `0x2B`, `0x2C`, `0x2D`, `0x30`), und der Vergleich des
Patches findet darin nichts Neues.

## Patch

Code ab `0xC01D7000` (512 Byte), Zustand `0xC01D7240` (64 Byte), Tabelle `0xC01D7400` (`0x700` Byte), alles im freien
`FF`-Block des Abbilds. Beide roten Builds bekommen dieselben Bytes. Der Builder prüft sechs Abschnitte der Firmware per
SHA-256 (Interrupt-Sperre, Sende-Hülle, beide Dienste, Auffrischung, Abfrage), bevor er baut.

| Haken | Stelle | Wirkung |
|---|---|---|
| Besuch | `0xC0096F74`, der Aufruf der Abfrage im Reihum-Dienst | Ruht der Part, läuft nur jeder 8. Besuch wie bisher. Die 7 anderen lässt der Haken ganz aus: er löscht das Fällig-Flag `0x1000` bei gesperrten Interrupts und springt hinter die Auffrischung (`0xC0096F88`). Das Budget von 4 bleibt unberührt, der Dienst kommt im selben Lauf zum nächsten Part |
| Auffrischung | `0xC0096F7C` und `0xC009701C`, beide Aufrufe | Merkt je Part, ob die Auffrischung etwas Neues gesendet hat. Nach etwas Neuem laufen die nächsten 2 Besuche voll |
| Sende-Hülle | `0xC0014CE8`, erster Befehl | Vergleicht die fünf periodischen Befehle mit der letzten Nachricht für denselben DSP-Platz; jeder andere Befehl zählt als neu. Der Haken hält keine Nachricht zurück und ändert keine |

Ein Part ruht, wenn alles zutrifft:

- Seine Flags sind genau `0x8000` (das Fällig-Flag nicht mitgerechnet): kein Ereignis, keine Release-Phase.
- Sein Vorrang-Byte ist 0.
- Seine letzten zwei Auffrischungen haben nur gesendet, was der DSP schon hatte.

Jeder Besuch, der läuft, ist der der Firmware, mit allen ihren Nachrichten. Der Patch lässt nur ganze Besuche aus, nie
eine einzelne Nachricht. Grund: im DSP-Modell (`tools/emu/dsp_model.py`) rechnen `0x2B` und `0x2C` die Rate des
Generators aus zwei Plätzen, und Befehl 9 überschreibt beide, wenn er die Vorlage des Parts in eine Stimme kopiert. Ob
eine einzelne wiederholte Nachricht entfallen darf, lässt sich nur mit dem echten DSP-Programm zeigen. Gezeigt ist es
nicht.

Mit EXIT beim Einschalten ([Notschalter](../patcher.md#notschalter)) und solange das Panel-Objekt fehlt, läuft an allen
vier Stellen nur der Code der Firmware. Der Speicher des Patches braucht keinen Startwert: `FF` liest sich als "ruht
nicht".

## Was es kostet

Ein Wert, der sich ohne Ereignis ändert (ein gedrehter Regler), und das Ende einer Stimme werden bis zu 8 Besuche später
bemerkt. Ein Besuch kommt alle 0,5 ms, das sind bis zu 4 ms. Danach laufen die Besuche voll, bis zwei Auffrischungen in
Folge nichts Neues gesendet haben.

Gemessen im Emulator (ein Pad gehalten, 12 mal den Level-Regler des Parts gestellt, Zeit vom Reglerwert bis zum neuen
Pegel an der Sende-Hülle): ohne Patch 0,4 bis 2,9 ms, mit Patch 0,5 bis 6,9 ms.

Nie ausgelassen wird ein Part mit Ereignis-Flag, in der Release-Phase oder mit Vorrang-Byte. Hergeleitet aus der Regel,
nicht gemessen: ein Part, dessen Werte sich laufend bewegen (LFO, Motion, lange Hüllkurve), sendet bei jeder
Auffrischung Neues und ruht darum nie. Solche Parts und Parts mit langem Release sparen nichts.

## Gemessen im Emulator

### Takt

Im Repository: `tools/emu/voice_refresh_cases.py`. Das Gerät startet ohne Flash-Daten, das Pattern ist die Vorlage der
Firmware, ein gehaltenes Pad lässt Part 1 klingen. Gezählt über 0,25 s, auf Hacktribe und Korg rot gleich:

| | Besuche | Abfragen | Auffrischungen |
|---|---:|---:|---:|
| mit Patch | 500 | 63 | 63 |
| mit Patch, EXIT beim Einschalten | 500 | 500 | 500 |

Die neun Fälle prüfen außerdem: jeder volle Besuch schickt alle fünf periodischen Befehle; nach einem Reglerwert kommt
der neue Pegel an, zwei Besuche laufen voll, dann ruht der Part wieder; in der Release-Phase läuft jeder Besuch; die
Note endet (Pegel fällt bis 1, Flags 0); mit Notschalter bleibt der Speicher des Patches `FF`.

Je Sekunde für Part 1, über 1 s gezählt (Laborlauf, 16 gehaltene Pads lassen in der Vorlage 11 Parts klingen):

| klingende Parts | ohne Patch: Abfragen / Auffrischungen | mit Patch |
|---:|---:|---:|
| 1 | 2000 / 1997 | 250 / 250 |
| 11 | 726 / 726 | 250 / 250 |

Ohne Patch teilt das Budget von 4 die Auffrischungen unter den klingenden Parts auf. Mit Patch wird ein ruhender Part
alle 4 ms voll bedient, egal wie viele klingen.

### Last

Last ist 1 minus Leerlaufanteil, gelesen am Leerlaufzähler, aus dem auch der LOAD METER rechnet, in der Gerätezeit des
Emulators ([Emulator](../emulator.md)). Laborlauf: Hacktribe mit dem BLECH-Satz, einmal ohne und einmal mit
`voice-refresh`, ein eigenes Pattern mit 16 Parts und kurzem Release (nicht im Repository), drei Szenen nacheinander, je
5 s. Zähler je Sekunde.

| Szene | Last ohne | Last mit | Auffrischungen ohne | mit | Sendungen ohne | mit |
|---|---:|---:|---:|---:|---:|---:|
| ein Part an | 23,8 % | 11,4 % | 1963 | 253 | 9884 | 1336 |
| zwei Parts an | 28,7 % | 13,7 % | 2326 | 363 | 11811 | 1994 |
| alle 16 Parts an | 65,4 % | 28,0 % | 5809 | 1583 | 29675 | 8544 |

Die Wartezeit einer Note in der Warteschlange sinkt im Mittel (ein Part 625 auf 397 µs, zwei Parts 818 auf 604 µs, alle
an 1859 auf 1568 µs); der höchste Wert bleibt bei alle an gleich groß (4,3 und 4,2 ms).

### Was am DSP ankommt

Verglichen ist je Szene alles, was die Sende-Hülle verlässt, ohne und mit Patch.

- Ein Part und zwei Parts: jeder Wertwechsel je DSP-Platz in derselben Reihenfolge (20 von 20 und 162 von 162), gleicher
  Endwert je Platz, alle übrigen Befehle in derselben Folge.
- Alle 16 Parts: die Ströme sind nicht gleich, weil die Zeiten andere sind. Die Nummer der Stimme, die eine Note bekommt,
  weicht ab. Nimmt man sie heraus, haben alle Befehle, die keinen einzelnen Platz setzen, dieselbe Folge, bis auf `0x16`
  (Pegelrampe): 913 statt 826 mal in 5 s.

Die Pegelnachrichten der Parts bei alle an (Befehl 0 und `0x16`, 15 Parts mit Noten), je Notenanfang und Notenende
gruppiert, Wiederholungen derselben Nachricht zusammengefasst. Beide Läufe haben 291 Gruppen und dieselben Formen, nur
anders verteilt:

| Form | ohne Patch | mit Patch |
|---|---:|---:|
| Anfang: Rampe auf 852, Rampe auf 1652, Pegel 4296, Pegel 4426 | 64 | 65 |
| Anfang: Rampe auf 852, Rampe auf 4296, Pegel 4426 | 34 | 41 |
| Anfang: Rampe auf 852, Rampe auf 1652, Pegel 4426 | 11 | 8 |
| Anfang: Rampe auf 852, Rampe auf 4296, Pegel 4296, Pegel 4426 | 7 | 2 |
| Anfang: Rampe auf 4426, zweimal mit anderer Rate | 50 | 50 |
| Ende: Pegel 366, 27, 1, Rampe auf 0 | 110 | 112 |
| Ende: Pegel 366, 27, 1, 0, Rampe auf 0 | 6 | 4 |
| übrige (Rampe auf 0 allein, Ende und Anfang ohne Pause) | 9 | 9 |

Welche Form die Firmware am Notenanfang nimmt, hängt am Zeitpunkt der ersten Auffrischungen; jede endet auf Pegel 4426.
Jedes Notenende führt über die Rampe auf 0. Die Firmware wiederholt diese Rampe: bei zwei Parts immer 3 mal, bei alle
an ohne Patch meist 2 mal (0, 1, 2, 3 Wiederholungen in 167, 33, 69, 18 Gruppen), mit Patch meist 3 mal (167, 6, 39,
75). Daher kommen die zusätzlichen `0x16`. Bei zwei Parts sind Formen und Wiederholungen in beiden Läufen gleich.

Zweimal derselbe Lauf ohne Patch gibt denselben Strom: der Emulator ist deterministisch, die Unterschiede bei alle an
kommen aus dem anderen Zeitablauf.

## Offen

- Der LOAD METER am Gerät mit und ohne Patch. Bis dahin ist die Wirkung am Gerät nicht gemessen.
- Der Klang. Der Emulator vergleicht Nachrichten, nicht Ton; ein Lauf mit dem echten DSP-Programm fehlt.
- Parts mit LFO, Motion oder langem Release (siehe oben, nur hergeleitet).
- Die blaue Electribe: ihre Stimmverwaltung ist nicht untersucht, der Patch gilt dort nicht.

## Am Gerät zu prüfen (Rot, Firmware mit `voice-refresh`)

1. LOAD METER bei einem dauernd klingenden Part und bei allen 16 Parts, jeweils mit und ohne EXIT beim Einschalten.
2. Hörvergleich mit und ohne EXIT beim Einschalten: gehaltene Note, kurze Noten, langes Release, ein Pattern mit Motion.
3. Regler bei gehaltener Note drehen (Level, Filter): keine hörbaren Stufen.
4. Ein Pattern mit allen 16 Parts: der Sequencer hält das Tempo.
