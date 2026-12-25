# MIDI

Deutsche Version | [English version](midi.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin sendet Noten, Controller und Programmwechsel und bekommt alles, was hereinkommt. Hier spielen die Pads ein Drumkit auf Kanal 10:

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.midi.noteOn(9, 36 + index, velocity);
  else korg.midi.noteOff(9, 36 + index);
});
```

## Gut zu wissen

- **Gesendet wird über DIN und USB zugleich,** auf demselben Weg wie die Nachrichten der Firmware.
- **`channel` zählt ab 0:** 0 ist Kanal 1. -1 ist der Kanal aus GLOBAL PARAMETERS.
- **Der MIDI SEND FILTER gilt auch für Plugins.** Mit Short oder Short + Program gehen Noten und Controller nicht hinaus, mit Short + Program auch
  Programmwechsel nicht. Der Aufruf gibt dann 0 zurück.
- **Empfangen** geht mit dem Ereignis `midiIn`, siehe [Ereignisse](events.md). Der Typ ist `status & 0xF0`, der Kanal `status & 0x0F`.

Quelle: [Messung](../messungen/2026-11-11-plugin-api30-midi.md) im Emulator.

## Aufrufe

<!-- reference -->

### `korg.midi.cc(channel, cc, value)`

Sendet einen CC über DIN und USB wie die Firmware ihre (channel 0 bis 15, -1 der globale MIDI-Kanal). Gibt 1 zurück, 0 wenn der MIDI SEND FILTER ihn zurückhält.

```js
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.midi.cc(-1, 74, value / 2);
});
```

- `channel`: -1 bis 15
- `cc`: 0 bis 127
- `value`: 0 bis 127

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 30.

### `korg.midi.noteOn(channel, note, velocity)`

Sendet Note On (channel 0 bis 15, -1 der globale Kanal). Gibt 1 zurück, 0 wenn der MIDI SEND FILTER sie zurückhält.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.midi.noteOn(9, 36 + index, velocity);
  else korg.midi.noteOff(9, 36 + index);
});
```

- `channel`: -1 bis 15
- `note`: 0 bis 127
- `velocity`: 1 bis 127

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 30.

### `korg.midi.noteOff(channel, note)`

Sendet Note Off mit Velocity 64, wie die Pads der Firmware. Gibt 1 zurück, 0 wenn der MIDI SEND FILTER sie zurückhält.

```js
korg.onEvent("beat", () => {
  korg.midi.noteOn(0, 60, 100);
  korg.after(120, () => { korg.midi.noteOff(0, 60); });
});
```

- `channel`: -1 bis 15
- `note`: 0 bis 127

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 30.

### `korg.midi.program(channel, program)`

Sendet einen Program Change. Nur MIDI SEND FILTER Short+Program hält ihn zurück. Gibt 1 zurück, 0 wenn zurückgehalten.

```js
korg.onEvent("patternChange", (index) => { korg.midi.program(0, index % 128); });
```

- `channel`: -1 bis 15
- `program`: 0 bis 127

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 30.

### `korg.midi.hold(type, on)`

Hält einen MIDI-Typ von der Firmware fern: 0 Note Off, 1 Note On, 2 Poly Pressure, 3 CC, 4 Program, 5 Channel Pressure, 6 Pitch Bend; midiIn kommt weiter, 0 gibt ihn frei.

```js
korg.onEvent("ready", () => { korg.midi.hold(3, 1); });
korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0xB0 && data1 == 1) korg.parts[0].cutoff = data2;
});
```

- `type`: 0 bis 6
- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 30.

Ein Typ bleibt gehalten, solange irgendein laufendes Plugin ihn hält. Endet ein Plugin, gibt es seine frei.

<!-- /reference -->

## Verwandt

- Kanal, Filter und Clock setzt man mit `korg.global`, siehe [Einstellungen und Menüseiten](settings.md).
