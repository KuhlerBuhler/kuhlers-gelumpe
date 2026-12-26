# Plugins für die Electribe

Deutsche Version | [English version](plugins.en.md) | [Français](plugins.fr.md)

Ein Plugin gibt der Electribe eine neue Funktion, etwa ein Lauflicht, ein Spiel auf dem Display oder eine eigene Menüseite. Man
schreibt es in einer Teilmenge von JavaScript, lädt es über die SD-Karte oder per USB aufs Gerät, und es läuft dort von selbst
beim Einschalten. Macht ein Plugin einen Fehler, schaltet die Electribe es ab, zeigt eine Meldung im Menü BLECH und läuft weiter.

## Dein erstes Plugin

1. In der App links **Plugins** und dann **Editor** öffnen, **Neues Plugin** anlegen, einen Namen geben und **App in TOOLS** wählen.
2. Den Text im Editor durch diesen ersetzen:

```js
korg.app("Hello", "TOOLS");
let count = 0;

function draw() {
  korg.display.clear();
  korg.display.text("Hello!", 4, 8);
  korg.display.textNumber("Pads: ", count, 4, 24);
}

korg.onEvent("open", draw);
korg.onEvent("pad", (index, down) => {
  if (down) { count += 1; draw(); }
});
```

3. **Vorschau** drücken. Die gezeichnete Electribe zeigt den Text, und jeder Klick auf ein Pad zählt eins hoch.
4. In der Vorschau **Proben** drücken. Die Probe spielt das Plugin einmal durch und nennt Zeilen, die dabei nicht
   gelaufen sind, hier die mit den Pads. Danach lässt es sich speichern, die App fragt wegen dieser Zeile einmal nach.
5. Die Electribe per USB verbinden und **Aufs Gerät** drücken. Steckt stattdessen die SD-Karte im Rechner, heißt der Knopf **Auf die
   Karte**.
6. Am Gerät MENU drücken, zu BLECH und dort zu PLUGINS gehen, das Plugin mit MENU öffnen und auf der Seite ACTIVE mit dem großen Rad
   einschalten. Danach steht „Hello“ im Menü BLECH unter TOOLS. MENU öffnet es, EXIT schließt es.

Was im Text passiert:

- `korg.app` ganz oben macht aus dem Plugin eine [App](glossary.md#app): ein Plugin mit eigenem Bildschirm.
- `korg.onEvent` sagt, wann etwas passiert: `open` beim Öffnen, `pad` bei jedem Anschlag und Loslassen eines Pads.
- `korg.display` zeichnet. Der Punkt 0, 0 ist die linke obere Ecke, das Display hat 128 mal 64 Punkte.

Ein Plugin ohne `korg.app` läuft im Hintergrund und braucht keinen Menüschritt.

## Rezepte

### Eine LED blinkt im Takt

Die TAP-LED geht auf jedem Schlag an und zwei Steps später aus.

```js
korg.onEvent("beat", () => { korg.led.TAP = 255; });
korg.onEvent("step", (step) => { if (step % 4 == 2) korg.led.TAP = 0; });
```

Mehr unter [LEDs](plugins/leds.md).

### Eine Taste bekommt eine neue Aufgabe

TAP schaltet Part 1 stumm und wieder an. `korg.keyHold` hält die Taste dabei von der Firmware fern.

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.parts[0].muted = korg.parts[0].muted ? 0 : 1;
});
```

Mehr unter [Tasten, Regler und Pads](plugins/controls.md).

### Das Display zeigt einen Wert

Eine App zeigt das Tempo der Electribe.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.textNumber("BPM ", korg.tempo / 10, 40, 28);
});
```

Mehr unter [Apps und das Display](plugins/display.md).

### Ein Pattern bekommt Noten

TAP setzt im gewählten Part auf jeden vierten Step eine Note.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP || korg.selectedPart > 15) return;
  for (let step = 0; step < 16; step += 4) korg.seq.setStep(korg.selectedPart, step, 60, 100);
});
```

Mehr unter [Steps und Motion](plugins/steps.md).

## Alle Seiten

<!-- pages -->

**Anfangen**

- [Sprache und Aufbau](plugins/language.md): Was ein Plugin schreiben darf, seine Grenzen und was bei einem Fehler passiert.

**Nachschlagen**

- [Ereignisse](plugins/events.md): Wann ein Plugin etwas tut: Tasten, Regler, Pads, Takt, Pattern, MIDI.
- [Zeit und Timer](plugins/timers.md): Etwas später oder regelmäßig tun.
- [Apps und das Display](plugins/display.md): Eine App anmelden, Text und Bilder zeichnen, Popups, Display-Licht.
- [LEDs](plugins/leds.md): LEDs setzen, lesen und für das Plugin behalten.
- [Tasten, Regler und Pads](plugins/controls.md): Eingaben lesen, von der Firmware fernhalten und selbst auslösen.
- [Alle Namen](plugins/names.md): Tasten, LEDs und Regler mit Name und Nummer.
- [Pattern, Parts und Transport](plugins/patterns.md): Tempo, Play und Stop, Pattern und Part wählen, Klangwerte lesen und setzen.
- [Steps und Motion](plugins/steps.md): Noten im Pattern lesen und schreiben, Motion-Spuren bearbeiten.
- [MIDI](plugins/midi.md): Noten, CC und Program Change senden und empfangen.
- [Pegel, Spektrum und Samples](plugins/audio.md): Den Ton messen und Daten der Samples lesen.
- [Werte und Dateien speichern](plugins/storage.md): Werte behalten, Datendateien und Bilder auf der Karte.
- [Einstellungen und Menüseiten](plugins/settings.md): Global-Menü, BLECH-Einstellungen und eigene Menüseiten.
- [Was ein Plugin erreicht](plugins/coverage.md): Jeder Teil der Electribe mit dem Aufruf, der ihn liest oder setzt.
- [Alte Plugins](plugins/old-calls.md): Ältere Schreibweisen und was heute dafür steht.

**Am Gerät**

- [Das Menü BLECH](plugins/blech-menu.md): Plugins am Gerät einschalten und alle Seiten des Menüs.
- [Karte und Dateiformat](plugins/card.md): Ordner und Dateien auf der SD-Karte.

**Mehr**

- [Der Editor](plugins/editor.md): Schreiben, Vorschau, Probe und Export.
- [Die Plugins im Katalog](plugins/examples.md): Bedienung und Technik der fertigen Plugins.
- [Teststand](plugins/status.md): Was im Emulator und was am Gerät geprüft ist.

<!-- /pages -->
