# Steps und Motion

Deutsche Version | [English version](steps.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin liest und schreibt die Steps des laufenden Patterns. Der Sequencer spielt sie beim nächsten Durchlauf, auch mitten im Spielen. Hier
schreibt TAP ein Arpeggio in den gewählten Part, in der Tonart des Patterns und so lang wie das Pattern:

```js
const chord = [0, 4, 7, 12];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  let part = korg.selectedPart;
  if (part > 15) return;
  korg.seq.clearPart(part);
  for (let step = 0; step < korg.pattern.current.length * 16; step += 2) {
    let note = 48 + korg.pattern.current.key + chord[(step / 2) % 4];
    korg.seq.setStep(part, step, note, step % 8 == 0 ? 110 : 80);
    korg.seq.setGate(part, step, 40);
  }
});
```

## Gut zu wissen

- **Steps zählen von 0 bis 63,** ein Takt hat 16. Ein Step hinter dem Ende des Patterns oder hinter LAST STEP wird geschrieben, aber nicht
  gespielt.
- **Noten sind MIDI-Noten.** 48 ist das C, auf dem die Tonart des Patterns aufsetzt.
- **Geschrieben wird nur das Pattern im Arbeitsspeicher.** WRITE speichert es. UNDO am Gerät (SHIFT und Edit links) nimmt nichts
  zurück.
- **Die Pads zeigen neue Steps sofort,** solange der Hauptbildschirm offen ist.
- **Ein mitlaufender Arpeggiator** schreibt im Ereignis `step` den Step, der als nächster kommt.
- **Alle 64 Steps passen in einen Handler.**

Der Sequencer spielt geschriebene Steps im Emulator ([Messung](../messungen/2026-10-26-plugin-steps.md)), am Gerät ist es nicht gehört.

## Einen Part aus einem anderen Pattern holen

Am einfachsten geht es mit `korg.part.copy`, siehe [Pattern, Parts und Transport](patterns.md). Nur die Steps und ausgewählte Werte kopiert
dieses Plugin, hier Part 1 von Pattern 5:

```js
const steps = new Array(768);
const fields = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15, 16, 18];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const part = korg.selectedPart;
  if (part > 15) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, part, 0);
  for (let i = 0; i < 15; i++) korg.seq.setPartValue(part, fields[i], korg.read.patternValue(4, 0, fields[i]));
});
```

Im Emulator ist der so kopierte Part nach WRITE und einem Patternwechsel Byte für Byte gleich.

## Motion

Eine Bewegung, die mit REC aufgenommen wurde, liegt auf einer von 24 Spuren des Patterns. Eine Spur gehört einem Part oder dem Master-Effekt
und hat ein Ziel, etwa Amp Level. Ein Plugin liest und ändert die Werte jeder belegten Spur. Eine neue Spur legt nur die Firmware an.

## Aufrufe

<!-- reference -->

### `korg.seq.setStep(part, step, note, velocity)`

Schreibt einen Step in das Pattern, das läuft: Note 0 bis 127 mit Velocity schaltet ihn an, Note -1 oder Velocity 0 aus. Das Gate bleibt.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let step = 0; step < 16; step += 4) korg.seq.setStep(0, step, 48, 100);
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63
- `note`: -1 bis 127
- `velocity`: 0 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 9.

Die Note kommt auf den ersten der vier Notenplätze, die anderen werden leer. Hat der Step davor ein TIE, klingt die Note weiter statt neu
anzuschlagen ([Messung](../messungen/2026-11-06-step-trigger.md)). Setze deshalb das Gate des Steps davor zuerst.

### `korg.seq.setGate(part, step, gate)`

Setzt das Gate eines Steps im Pattern, das läuft, 0 bis 127; 127 bindet an die nächste Note.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.seq.setStep(0, 0, 48, 100);
  korg.seq.setGate(0, 0, 127);
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63
- `gate`: 0 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 9.

96 ist ein ganzer Step, jeder Wert darüber ist ein TIE.

### `korg.seq.clearPart(part)`

Schaltet alle 64 Steps eines Parts im Pattern, das läuft, aus.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.seq.clearPart(korg.selectedPart);
});
```

- `part`: 0 bis 15

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 9.

Noten, Gates und Velocity bleiben stehen, nur an ist kein Step mehr.

### `korg.seq.getOn(part, step)`

Gibt 1 zurück, wenn der Step im Pattern, das läuft, an ist, sonst 0.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getOn(0, step) ? 255 : 0;
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 22.

### `korg.seq.getNote(part, step, slot)`

Gibt die Note auf Notenplatz slot (0 bis 3) des Steps zurück, 0 bis 127, oder -1, wenn der Platz leer ist.

```js
korg.onEvent("step", (step) => {
  if (korg.seq.getOn(0, step)) korg.led.TAP = korg.seq.getNote(0, step, 0) * 2;
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63
- `slot`: 0 bis 3

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 22.

### `korg.seq.getGate(part, step)`

Gibt das Gate-Byte des Steps zurück, wie es im Pattern steht: 0 bis 96, 127 setzt der Step-Edit der Firmware für TIE, andere Werte wie 255 kommen in Patterns vor.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getGate(0, step) > 96 ? 255 : 0;
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 22.

Der Sequencer spielt jeden Wert über 96 als TIE.

### `korg.seq.getVelocity(part, step)`

Gibt die Velocity des Steps zurück, wie sie im Pattern steht.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getVelocity(0, step) * 2;
});
```

- `part`: 0 bis 15
- `step`: 0 bis 63

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 22.

### `korg.seq.writeSteps(array, part, first)`

Schreibt Step-Einträge zu je 12 Plätzen (an, Gate, Velocity, Trigger, 4 Noten, 4 ungeschrieben) in Part part ab Step first, geklemmt. Gibt die Zahl der Steps zurück.

```js
const steps = new Array(192);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 16; i++) {
    steps[i * 12] = i % 4 == 0;
    steps[i * 12 + 1] = 48;
    steps[i * 12 + 2] = 100;
    steps[i * 12 + 3] = 1;
    steps[i * 12 + 4] = 49;
  }
  korg.seq.writeSteps(steps, 0, 0);
});
```

- `array`: ein globales Feld
- `part`: 0 bis 15
- `first`: 0 bis 63

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 14.

Die vier Notenplätze tragen die MIDI-Note plus 1, 0 ist leer. Es schreibt so viele ganze Steps, wie das Feld hat, höchstens bis Step 63.

### `korg.read.patternBytes(array, pattern, offset)`

Liest Bytes des Patterns (-1 das im RAM, 0 bis 249 die Bank) ab offset ins Feld, ein Byte je Platz. Gibt zurück, wie viele.

```js
const steps = new Array(768);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, 0, 0);
});
```

- `array`: ein globales Feld
- `pattern`: -1 bis 249
- `offset`: 0 bis 16383

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 14.

Ein Pattern hat 16384 Byte. Part `p` beginnt bei 2048 + 816 × `p`, sein Step `s` 48 + 12 × `s` dahinter. Alle Stellen stehen in
`data/map/pattern.mjs`.

### `korg.motion.enabled`

1, wenn der gewählte Part seine Motion Sequence spielt, 0, wenn sie aus ist. Setzen drückt einmal TAP, wenn der Patch tap-motion an ist und der Wert sich ändert; ohne den Patch ändert sich nichts.

```js
korg.onEvent("beat", () => { korg.led.TAP = korg.motion.enabled * 255; });
```

- Wert: ganze Zahl

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 28.

Für jeden Part einzeln geht es mit `korg.parts[i].motionMode`, auch ohne den Patch.

### `korg.motion.lane(lane)`

Wem Motion-Spur lane (0 bis 23) des bearbeiteten Patterns gehört: 0 niemandem, 1 bis 16 Part 1 bis 16, 17 dem Master-Effekt.

```js
let used = 0;
korg.onEvent("patternChange", (index) => {
  used = 0;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) > 0) used += 1;
});
```

- `lane`: 0 bis 23

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 28.

Bei REC belegt die Firmware die nächste freie Spur. Quelle: [Messung](../messungen/2026-11-11-plugin-api28-motion.md) im Emulator auf Hacktribe, rot und blau.

### `korg.motion.destination(lane)`

Das Ziel, das die Firmware für Motion-Spur lane (0 bis 23) aufgenommen hat, nach der Korg-Liste (10 Amp Level, 15 und 16 Master FX X und Y, 19 MFX-Pad an/aus).

```js
let levelLane = -1;
korg.onEvent("patternChange", (index) => {
  levelLane = -1;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) == 1 && korg.motion.destination(i) == 10) levelLane = i;
});
```

- `lane`: 0 bis 23

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 28.

### `korg.motion.value(lane, step)`

Der aufgenommene Wert von Motion-Spur lane (0 bis 23) bei Schritt step (0 bis 63), 0 bis 127, -1 ohne Eintrag.

```js
korg.onEvent("step", (step) => {
  const value = korg.motion.value(0, step);
  if (value >= 0) korg.led.TAP = value * 2;
});
```

- `lane`: 0 bis 23
- `step`: 0 bis 63

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 28.

Die Firmware hält Regler halbiert: ein Regler auf 200 liest sich als 100.

### `korg.motion.setValue(lane, step, value)`

Nimmt value (0 bis 127) bei Schritt step von Motion-Spur lane auf, -1 leert den Schritt. Nur auf einer Spur, die jemandem gehört.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP || korg.motion.lane(0) == 0) return;
  for (let step = 0; step < 64; step++) korg.motion.setValue(0, step, step * 2);
});
```

- `lane`: 0 bis 23
- `step`: 0 bis 63
- `value`: -1 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 28.

### `korg.motion.output(lane)`

Was die Motion-Wiedergabe gerade für Spur lane (0 bis 23) sendet, 0 bis 127, -1 wenn still.

```js
korg.onEvent("frame", () => {
  const now = korg.motion.output(0);
  korg.led.TAP = now < 0 ? 0 : now * 2;
});
```

- `lane`: 0 bis 23

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 28.

### `korg.motion.clearLane(lane)`

Löscht Motion-Spur lane (0 bis 23) wie die Firmware: die Spur ist wieder frei und spielt nicht mehr.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearLane(0);
});
```

- `lane`: 0 bis 23

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 28.

### `korg.motion.clearPart(part)`

Löscht alle Motion-Spuren von Part part (0 bis 15), wie Part Util CLEAR MOTION.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.motion.clearPart(korg.selectedPart);
});
```

- `part`: 0 bis 15

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 28.

### `korg.motion.clearMfx()`

Löscht alle Motion-Spuren des Master-Effekts, wie CLEAR MFX MOTION im Pattern-Menü.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearMfx();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 28.

<!-- /reference -->

## Verwandt

- `korg.parts[i].lastStep`, `motionMode` und die übrigen Werte stehen unter [Pattern, Parts und Transport](patterns.md).
