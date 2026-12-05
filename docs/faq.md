# Häufige Fragen

Kurze Antworten auf Fragen, die Neue stellen. Jede Antwort sagt dazu, was
belegt ist und was offen bleibt. Marker wie überall in den Docs: **gemessen**, **offline**,
**hergeleitet**, **offen**.

## Geht mein Gerät kaputt, wenn ich BLECHTRIBE aufspiele?

Kurz: Ein Fall, in dem ein Gerät durch die Software dauerhaft beschädigt wurde, ist nicht bekannt, ganz
ausschließen kann ihn niemand. Der übliche Weg zurück ist am Gerät geübt. Ein Versprechen, dass nie etwas
schiefgeht, geben diese Docs nicht.

- **BLECHTRIBE kommt wie ein Update von Korg**, über SOFTWARE UPDATE von der SD-Karte. Der Rückweg über denselben
  Weg ist am Gerät geübt: eine Firmware aus dem Patcher hin, das Original zurück (**gemessen**, 10. Oktober,
  [Rückweg geübt](messungen/2026-10-10-rueckweg-geuebt.md)).
- **Das Startprogramm ([Bootloader](glossary.md#bootloader)) wird nie angefasst.** Der Patcher fasst es nicht an, und der Editor sperrt
  den Bereich (Flash `[0, 0x20000)`, [Sperrliste](speicherbereiche.md#die-sperrliste-als-maschinenregel)).
- **Was trotzdem passieren kann**, aus [Was kaputtgehen kann](patcher.md#was-kaputtgehen-kann):
  - Die Firmware stürzt ab oder hängt im Betrieb: Neustart.
  - Die geflashte Firmware startet nicht und das Gerät fragt nach einem Update: Korgs Original-VSB von der
    SD-Karte (laut Hacktribe-Doku, selbst nicht durchgespielt).
  - Die Firmware hängt, bevor die Update-Abfrage kommt: nur [JTAG](glossary.md#jtag), auch wenn niemand den Bootloader angefasst
    hat. Dagegen helfen die Regeln (zum Beispiel: keine Patches in der [Startphase](glossary.md#startphase)) und die Prüfungen vor dem
    Export.
  - Das Startprogramm ist überschrieben: nur JTAG. Der Patcher fasst es nie an.
  - Hardwareschaden durch Software: kein Fall bekannt, nicht ausgeschlossen.
  - **offen:** die Rettung, wenn die laufende Firmware nicht mehr startet, siehe [Rettung](rettung.md).
- **Vorher lesen:** Jede Anleitung für den Gerätetest beginnt mit einer Warnung und beschreibt den Weg
  zurück, bevor die Schritte kommen ([Gerätetests](geraetetests/README.md)). Wer es macht, macht es auf
  eigenes Risiko und ohne Gewähr.

## Kann ich zurück zu Korgs Original, auch auf der blauen?

Ja. Korgs unveränderte Datei kommt wie ein normales Update zurück, die blaue mit BLECHTRIBE nimmt sie aus
`KORG/blechtribe/System/`. Im Emulator schreibt das Update nur den Firmware-Bereich und danach ist der Flash byteweise wie vorher
(**gemessen**, Emulator); am echten blauen Gerät ist der Weg noch **offen**. Läuft [Hacktribe](glossary.md#hacktribe) auf der blauen, braucht die Datei zwei
geänderte Kopf-Bytes, die Seite Blechy macht sie. Schritt für Schritt: [Zurück zu Korgs Original](original-zurueck.md).

## Der Patcher sagt "Nicht erkannt"

Der Patcher nimmt nur zwei Dateien an: Hacktribe 2.02 oder Korgs unverändertes Original 2.02 (**offline**, Texte
im Patcher). Jede andere Datei meldet er als "Nicht erkannt" und nennt den Grund.

- **Meist ist es die Datei von deiner SD-Karte oder deiner Electribe.** Die ist oft nicht mehr Korgs unveränderte
  Datei. Lade Korgs System Updater 2.02 neu, der Patcher kann ihn selbst von Korg holen (**hergeleitet**, mehrere
  Fälle im Discord im Oktober 2026, rot und blau).
- **Für die blaue** sagt der Patcher das selbst: die Datei aus Korgs Zip nehmen, nicht die von der SD-Karte
  (**offline**).

## Die Electribe sagt "Error, No File". Was ist falsch?

Kurz: Name, Ordner oder der Ordner einer anderen Firmware. Die Seite Blechy im Editor ([Rettung](rettung.md)) geht es mit dir durch.

- **Der Name ist genau `SYSTEM.VSB`.** Lädst du die Datei ein zweites Mal herunter, nennt der Browser sie oft
  `SYSTEM (1).VSB`. Umbenennen. Blendet der Rechner Endungen aus, wird daraus leicht `SYSTEM.VSB.VSB`.
- **Sie liegt im Unterordner `System`**, also `KORG/<Ordner>/System/SYSTEM.VSB`. Fehlt `System`, leg ihn an.
- **Der Ordner der Firmware, die jetzt läuft:** `electribe sampler` (Korgs rote), `electribe` (Korgs blaue),
  `hacktribe` oder `blechtribe`. Benenn keinen Ordner um: `blechtribe` nimmt die Firmware erst, wenn BLECHTRIBE läuft.
- **Im Patcher die richtige Electribe gewählt?** Für die rote und die blaue nennt er verschiedene Ordner. Der Patcher
  sagt am Ende, wohin die Datei gehört.

Die Fälle stammen aus dem Discord (**gemessen**, Chat und Fotos). Welche Datei wohin gehört:
[Rettung, Welche Datei in welchen Ordner](rettung.md#welche-datei-in-welchen-ordner).

## Die Electribe sagt "Error, Invalid File"

Die Firmware hat eine Datei gefunden, die nicht zu ihr passt, und schreibt nichts (**offline**, Emulator).

- **Aus dem Patcher:** meist für die andere Electribe gepatcht. Neu patchen und die Farbe des Geräts wählen.
- **Beim Einschalten auf einer blauen, auf der früher Hacktribe war:** Sie kann sich beim Start noch für einen Sampler
  halten und nimmt dann nur eine Sampler-Datei unter `KORG/electribe sampler/System/` (**hergeleitet**, ein Gerätefall
  im Discord, welcher Weg dort half, ist **offen**).
- **Zurück zu Korgs blauer Firmware, während Hacktribe läuft:** Die Datei braucht zwei geänderte Kopf-Bytes, siehe
  [Rettung](rettung.md#welche-datei-in-welchen-ordner). Die Seite Blechy macht die Datei aus deiner
  Korg-Datei, siehe [Zurück zu Korgs Original](original-zurueck.md).

## Die App findet meine Electribe nicht

- **Oben "Echtes Gerät" gewählt?** Nur in diesem Modus verbindet die App, auch automatisch (**offline**, Code).
- **Ports, die auf `PAD/KNOB` oder `SOUND` enden** (Einstellungen, MIDI-Bericht): Das ist Korgs eigener
  USB-MIDI-Treiber. Unter Windows kommen über ihn die Antworten der Electribe nicht an, entfern ihn im Geräte-Manager
  (**gemessen**, Windows, 28.10.). Am Mac ist das **offen**: dann den MIDI-Bericht ins Discord posten.
- **Gar keine Electribe im Bericht:** eingeschaltet, Datenkabel statt Ladekabel, anderer USB-Anschluss
  (**hergeleitet**).

[Blechy](glossary.md#blechy) liest den MIDI-Bericht selbst und sagt, welcher Fall es ist.

## Mein Pattern-Export zeigt alte Patterns, oder es kommt nichts Neues auf die Karte

Kein Fehler in BLECHTRIBE ([Messung](messungen/2026-10-28-pattern-export.md), **gemessen** im Emulator):

- **Erst WRITE, dann EXPORT PATTERN.** Der Export schreibt das gespeicherte Pattern, Änderungen ohne WRITE sind nicht
  in der Datei. Korgs und Hacktribes Firmware machen es genauso.
- **Exporte liegen ab 1.5 in `KORG/blechtribe/Patterns/`**, EXPORT PATTERN und EXPORT ALL PATTERN. IMPORT PATTERN und
  IMPORT ALL PATTERN öffnen dort. Die Übernahme beim ersten Start kopiert den alten Ordner nach `KORG/blechtribe/` und lässt
  ihn stehen, ältere Exporte liegen also direkt in `KORG/blechtribe/`.
- **Auf der blauen** liegen Exporte direkt in `KORG/blechtribe/`, ohne `Patterns/`, die alten Patterns bleiben in `KORG/electribe/`.
  Eine Frage zur Übernahme kommt dort nur, wenn in `KORG/electribe/` eine Pattern-Sicherung liegt und in `KORG/blechtribe/` keine.
- **Das Datum ist immer der 01.01.2014**, die Electribe hat keine Uhr. Ein Export mit demselben Namen ersetzt die Datei,
  am Rechner sieht der Ordner gleich aus.

## Die Sicherung in `Patterns/` überschreibt beim Start meine Patterns

So gewollt (ab 1.5, rot und Hacktribe). Liegt `KORG/blechtribe/Patterns/electribe_sampler_allpattern.e2sallpat` auf der
Karte, lädt jeder Start sie: jedes Pattern der Datei, das anders ist als im Gerät, wird in den Flash geschrieben, gleiche
bleiben unberührt. Die Ladeanimation zählt das mit. Nur diese eine Datei, andere Namen lädt der Start nicht, auch keine
Globals (das macht nur IMPORT ALL PATTERN von Hand).

- **Was du am Gerät mit WRITE speicherst, ohne danach EXPORT ALL PATTERN, ist beim nächsten Start wieder der Stand der
  Datei.** Also nach dem Speichern exportieren, oder die Datei umbenennen oder löschen.
- **Start ohne die Datei**: EXIT beim Einschalten halten lädt nichts, oder Karte ohne die Datei stecken.
- Eine Datei mit weniger Patterns ändert nur ihre eigenen, kaputte Patterns (ohne Anfangs- oder Endmarke) lässt der Start aus.
