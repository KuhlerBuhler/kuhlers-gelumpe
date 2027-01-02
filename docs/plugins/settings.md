# Einstellungen und Menüseiten

Deutsche Version | [English version](settings.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin kann eine eigene Seite ins Menü BLECH stellen und die Einstellungen der Electribe lesen und ändern. Hier stellt eine Seite das
Tempo eines Blinkers:

```js
let speed = korg.store.get(0, 4);
const page = korg.menu.add("Blink Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id != page) return;
  speed = value;
  korg.store[0] = value;
  korg.store.save();
});
korg.onEvent("step", (step) => { korg.led.TAP = step % speed == 0 ? 255 : 0; });
```

Die Seite steht am Gerät beim Plugin: BLECH, PLUGINS, das Plugin öffnen und mit EDIT blättern. Das große Rad ändert den Wert.

## Gut zu wissen

- **Ein gesetzter Wert wirkt sofort,** wie am Rad im Menü. Nur MFX 2 gilt erst nach dem nächsten Einschalten.
- **Ein Wert außerhalb des Bereichs** wird auf die nächste Grenze gesetzt und in `korg.system.repairs` gezählt. Steht er fest im Code, meldet ihn
  schon der Editor.
- **Setz zurück, was nur vorübergehend sein soll.** Merk dir den alten Wert in `open` und setz ihn in `close`.
- **Fehlt eine Funktion in deiner Firmware,** ändert das Setzen nichts, etwa bei TUBE oder KNOB LEDS.

## Was nach dem Ausschalten bleibt

- **`korg.menu.blech`** bleibt, wenn jemand WRITE auf einer Seite des Menüs BLECH drückt oder das Plugin `korg.menu.blech.write()` ruft. Mit AUTO SAVE
  reicht es auch, das Menü nach einer Änderung zu verlassen. Ausnahme ist `initPattern`: es bleibt immer.
- **`korg.global`** speichert die Firmware beim Ausschalten und bei WRITE in GLOBAL PARAMETERS. Ein Wert, den ein Plugin setzt, bleibt also, auch
  wenn das Plugin danach nicht mehr läuft.
- **Ein fremdes Plugin** startet erst, wenn du am Gerät mit WRITE zustimmst. Damit erlaubst du ihm auch, Einstellungen dauerhaft zu ändern.

## Farben

Die Seiten im Menü zeigen Farben als Farbton, Sättigung und Helligkeit. Gespeichert und hier lesbar sind Rot, Grün und Blau mit je 0 bis 15. Stehen
alle drei auf 0, gelten die Farben der Firmware.

## Aufrufe und Werte

<!-- reference -->

### `korg.menu.add(label, min, max, value)`

Legt eine Seite im Menü BLECH an und gibt ihre Nummer zurück, -1 wenn alle Plätze belegt sind. Dreht der Nutzer daran, kommt das Ereignis menu.

```js
let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});
```

- `label`: Text, höchstens 31 Zeichen
- `min`: -1000000 bis 1000000
- `max`: -1000000 bis 1000000
- `value`: -1000000 bis 1000000

Gibt eine ganze Zahl zurück. Erlaubt nur im Rumpf und in `ready`. Ab API 4.

Der Name hat höchstens 15 Zeichen, alle Plugins zusammen haben 12 Seiten. Derselbe Name vom selben Plugin ist dieselbe Seite.

### `korg.menu.blech.write()`

Schreibt die Einstellungen des Menüs BLECH auf die Karte wie WRITE auf einer Seite, einen Moment später und nur, solange der Hauptbildschirm oder BLECH offen ist. Ohne sie bleiben die Werte im RAM.

```js
korg.app("Invert", "TOOLS");
korg.onEvent("open", () => {
  korg.menu.blech.customizations.display.invert = 1 - korg.menu.blech.customizations.display.invert;
  korg.menu.blech.write();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 17.

Geschrieben wird frühestens 2 Sekunden nach dem letzten Mal. Ruf es sparsam, etwa wenn ein Wert dauerhaft bleiben soll.

### `korg.menu.blech.customizations.display`

```js
let light = 15;
korg.app("Dark", "TOOLS");
korg.onEvent("open", () => {
  light = korg.menu.blech.customizations.display.intensity;
  korg.menu.blech.customizations.display.intensity = 0;
});
korg.onEvent("close", () => { korg.menu.blech.customizations.display.intensity = light; });
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.display.intensity` | Helligkeit des Display-Lichts, 0 (aus) bis 15 (voll), wie die Seite INTENSITY; WRITE im Menü behält sie. | 0 bis 15 | ja | 10 |
| `korg.menu.blech.customizations.display.red` | Rotanteil des Display-Lichts, 0 bis 15. Alle drei auf 0 ist das Weiß der Firmware. Die Seiten BACKLIGHT HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.display.green` | Grünanteil des Display-Lichts, 0 bis 15. Alle drei auf 0 ist das Weiß der Firmware. Die Seiten BACKLIGHT HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.display.blue` | Blauanteil des Display-Lichts, 0 bis 15. Alle drei auf 0 ist das Weiß der Firmware. Die Seiten BACKLIGHT HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.display.invert` | Ob das Display invertiert ist (1) oder nicht (0), wie die Seite DISPLAY INVERT. | 0 bis 1 | ja | 17 |
| `korg.menu.blech.customizations.display.loadMeter` | LOAD METER: ob die Last des Prozessors auf dem Hauptbildschirm steht (1) oder nicht (0). Wirkt sofort. | 0 bis 1 | ja | 37 |

### `korg.menu.blech.customizations.led`

```js
korg.onEvent("play", () => {
  korg.menu.blech.customizations.led.mode = 1;
  korg.menu.blech.customizations.led.red = 15;
});
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.led.mode` | Die unteren LEDs: 0 Meter, 1 Farbe, 2 aus, wie die Seite BOTTOM LEDS. | 0 bis 2 | ja | 17 |
| `korg.menu.blech.customizations.led.red` | Rotanteil der unteren LEDs, 0 bis 15. Alle drei auf 0 sind die Farben der Firmware. Die Seiten LED HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.led.green` | Grünanteil der unteren LEDs, 0 bis 15. Alle drei auf 0 sind die Farben der Firmware. Die Seiten LED HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.led.blue` | Blauanteil der unteren LEDs, 0 bis 15. Alle drei auf 0 sind die Farben der Firmware. Die Seiten LED HUE, SAT und BRIGHT zeigen die Farbe als Farbton, Sättigung und Helligkeit. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.led.meter.still` | Farbe von METER STILL, dem Meter in Ruhe: 0 Firmware, 1 bis 7 weiß, rot, grün, blau, gelb, cyan, rosa, 8 Regenbogen, 9 aus. | 0 bis 9 | ja | 17 |
| `korg.menu.blech.customizations.led.meter.low` | Farbe von METER LOW: 0 Firmware, 1 bis 7 weiß, rot, grün, blau, gelb, cyan, rosa. | 0 bis 7 | ja | 17 |
| `korg.menu.blech.customizations.led.meter.mid` | Farbe von METER MID: 0 Firmware, 1 bis 7 weiß, rot, grün, blau, gelb, cyan, rosa. | 0 bis 7 | ja | 17 |
| `korg.menu.blech.customizations.led.meter.loud` | Farbe von METER LOUD: 0 Firmware, 1 bis 7 weiß, rot, grün, blau, gelb, cyan, rosa, 8 Regenbogen. | 0 bis 8 | ja | 17 |
| `korg.menu.blech.customizations.led.knobLeds` | KNOB LEDS: 1 die LEDs hinter den fünf Reglern leuchten wie in der Firmware, 0 sie bleiben dunkel. Wirkt sofort. | 0 bis 1 | ja | 36 |

### `korg.menu.blech.customizations.padColor`

```js
korg.onEvent("rec", () => { korg.menu.blech.customizations.padColor.part = 0; });
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.padColor.part` | PAD COLOR, die Farbe der leuchtenden Pads: 0 rot, 1 blau, 2 rosa. Sie ist nie gleich SELECT COLOR: ein Schreiben, das beide gleich machen würde, vertauscht sie. | 0 bis 2 | ja | 17 |
| `korg.menu.blech.customizations.padColor.select` | SELECT COLOR, die Farbe des gewählten Pads: 0 rot, 1 blau, 2 rosa. Sie ist nie gleich PAD COLOR: ein Schreiben, das beide gleich machen würde, vertauscht sie. | 0 bis 2 | ja | 17 |
| `korg.menu.blech.customizations.padColor.overlap` | OVERLAP, die Farbe eines Pads, das leuchtet und gewählt ist: 0 die Farbe, die bleibt, 1 rot, 2 blau, 3 rosa. | 0 bis 3 | ja | 17 |

### `korg.menu.blech.customizations.powerSave`

```js
korg.onEvent("ready", () => { korg.menu.blech.customizations.powerSave.idleSave = 2; });
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.powerSave.displayLight` | DISPLAY LIGHT im Power Save: 0 das eigene Dimmen der Firmware, 1 bis 15 das Licht in dieser Stärke. | 0 bis 15 | ja | 17 |
| `korg.menu.blech.customizations.powerSave.ledDimming` | LED DIMMING im Power Save als Helligkeitsstufe, 0 bis 5: 5 nicht gedimmt, 1 am dunkelsten, 0 aus. | 0 bis 5 | ja | 17 |
| `korg.menu.blech.customizations.powerSave.idleSave` | IDLE SAVE: 0 aus, 1 an (Licht und LEDs dimmen ohne Bedienung, auch am Netzteil), 2 nur auf Batterie (die Vorgabe). 0 weckt ein gedimmtes Gerät, 2 am Netzteil auch; jedes Schreiben startet die Zeit neu. | 0 bis 2 | ja | 37 |

Jedes Setzen von `idleSave` startet die Zeit bis zum Dimmen und bis zum Ausschalten neu. Setz es also nicht in jedem Takt.

### `korg.menu.blech.features`

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.menu.blech.features.noteAssist = 1 - korg.menu.blech.features.noteAssist;
});
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.menu.blech.features.mfx2` | MFX 2 an (1) oder aus (0). Es gilt ab dem nächsten Start, die Seite sagt das. | 0 bis 1 | ja | 17 |
| `korg.menu.blech.features.patternConfirm` | PATTERN CONFIRM: ob ein Patternwechsel auf einen zweiten Druck wartet (1) oder nicht (0). Wirkt sofort. | 0 bis 1 | ja | 17 |
| `korg.menu.blech.features.tapMotion` | TAP MOTION: 0 aus, 1 an, 2 einmal. Wirkt sofort. | 0 bis 2 | ja | 17 |
| `korg.menu.blech.features.noteAssist` | NOTE ASSIST: ob die Pads die Noten zeigen, die passen (1), oder nicht (0). Wirkt sofort. | 0 bis 1 | ja | 17 |
| `korg.menu.blech.features.lastPattern` | LAST PATTERN: ob das Gerät beim Einschalten das zuletzt gewählte Pattern öffnet (1) oder nicht (0). | 0 bis 1 | ja | 17 |
| `korg.menu.blech.features.stereo1Pad` | STEREO 1 PAD: ob ein Stereo-Sample nur seinen eigenen Pad belegt (1) oder nicht (0). | 0 bis 1 | ja | 17 |
| `korg.menu.blech.features.initPattern` | SET INIT PATTERN: das Pattern, das INITIALIZE PATTERN kopiert, 0 die Vorlage der Firmware, 1 bis 250 ein Pattern, wie die Seite es zählt. | 0 bis 250 | ja | 17 |
| `korg.menu.blech.features.glideChain` | GLIDE CHAIN: ob das Tempo in der Kette zum nächsten Pattern gleitet (1) oder nicht (0). | 0 bis 1 | ja | 37 |
| `korg.menu.blech.features.glideSwitch` | GLIDE SWITCH: ob das Tempo zu einem mit MENU bestätigten Pattern gleitet (1) oder nicht (0). | 0 bis 1 | ja | 37 |
| `korg.menu.blech.features.tube` | TUBE: 1 der Röhrenklang am Ausgang ist an (mit TUBE DRIVE), 0 aus. Ohne Röhrenkurve in der Firmware 0, Schreiben ändert dann nichts. | 0 bis 1 | ja | 41 |
| `korg.menu.blech.features.tubeDrive` | TUBE DRIVE: wie kräftig die Röhre angetrieben wird, 1 bis 7. Mit TUBE an sofort hörbar, sonst beim nächsten Anschalten. | 1 bis 7 | ja | 41 |
| `korg.menu.blech.features.tubeAsym` | TUBE ASYM: wie ungleich die beiden Hälften der Welle gerundet werden, 0 bis 7, mehr klingt wärmer. Mit TUBE an sofort hörbar. | 0 bis 7 | ja | 41 |

### `korg.global`

```js
let before = 0;
korg.app("Metronome", "TOOLS");
korg.onEvent("open", () => {
  before = korg.global.metronome;
  korg.global.metronome = 4;
});
korg.onEvent("close", () => { korg.global.metronome = before; });
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.global.triggerMode` | TRIGGER MODE: 0 Normal, 1 Seq 1st, 2 Seq Play | 0 bis 2 | ja | 20 |
| `korg.global.velocityCurve` | VELOCITY CURVE: 0 Heavy, 1 Normal, 2 Light, 3 Const96 | 0 bis 3 | ja | 20 |
| `korg.global.clockMode` | CLOCK MODE: 0 Internal, 1 Auto, 2 External USB, 3 External MIDI, 4 External Sync | 0 bis 4 | ja | 20 |
| `korg.global.midiChannel` | GLOBAL MIDI CH.: 0 bis 15 für Kanal 1 bis 16 | 0 bis 15 | ja | 20 |
| `korg.global.receiveFilter` | MIDI RECEIVE FILTER: 0 Off, 1 Short, 2 Short + Program | 0 bis 2 | ja | 20 |
| `korg.global.sendFilter` | MIDI SEND FILTER: 0 Off, 1 Short, 2 Short + Program | 0 bis 2 | ja | 20 |
| `korg.global.syncPolarity` | SYNC POLARITY: 0 Hi, 1 Lo | 0 bis 1 | ja | 20 |
| `korg.global.syncResolution` | SYNC UNIT: 0 1 Step, 1 2 Steps | 0 bis 1 | ja | 20 |
| `korg.global.metronome` | METRONOME: 0 Off, 1 Rec 0, 2 Rec 1, 3 Rec 2, 4 On | 0 bis 4 | ja | 20 |
| `korg.global.tempoLock` | TEMPO LOCK: 0 Off, 1 On | 0 bis 1 | ja | 20 |
| `korg.global.knobMode` | KNOB MODE: 0 Jump, 1 Catch, 2 Value Scale | 0 bis 2 | ja | 20 |
| `korg.global.touchScaleRange` | TOUCH SCALE RANGE: Oktaven, 0 spielt nur den Grundton | 0 bis 4 | ja | 20 |
| `korg.global.lcdContrast` | LCD CONTRAST: 18 bis 42, das Display zeigt 1 bis 25 | 18 bis 42 | ja | 20 |
| `korg.global.audioInThru` | AUDIO IN THRU: 0 Off, 1 On | 0 bis 1 | ja | 20 |
| `korg.global.batteryType` | BATTERY TYPE: 0 Ni-MH, 1 Alkali | 0 bis 1 | ja | 20 |
| `korg.global.autoPowerOff` | AUTO POWER OFF: 0 Disable, 1 4 hours | 0 bis 1 | ja | 20 |
| `korg.global.powerSave` | POWER SAVE MODE: 0 Disable, 1 Auto, 2 Enable | 0 bis 2 | ja | 20 |
| `korg.global.patternChangeLock` | PTN. CHANGE LOCK: 0 Off, 1 On | 0 bis 1 | ja | 20 |
| `korg.global.chainMode` | CHAIN MODE: 0 Off, 1 On | 0 bis 1 | ja | 20 |

Setzen ruft dieselbe Funktion wie das Menü, der Wert wirkt sofort. Nur `clockMode` lehnt die Firmware wie im Menü ab, solange der Transport in ihrem Zustand 6 bis 9 ist.
Im Emulator gemessen auf Hacktribe, rot und blau, am Gerät nicht ([Messung](../messungen/2026-11-05-plugin-api20-globals.md)).

### `korg.system`

```js
korg.app("Battery", "TOOLS");
korg.onEvent("open", () => {
  if (korg.system.power == 1) korg.display.text("Mains", 4, 2);
  else korg.display.textNumber("Battery ", korg.system.battery, 4, 2);
});
```

| Name | Bedeutung | Bereich | Setzen | Ab API |
|---|---|---|---|---|
| `korg.system.repairs` | Wie viele Werte seit dem Start außerhalb ihres Bereichs lagen und geklemmt oder zurückgesetzt wurden. | 0 bis 2147483647 | nein | 10 |
| `korg.system.testMode` | Ob der Test-Modus an ist (1): Display, Licht und alle LEDs dunkel, Auto Power Off angehalten. Schalten nur über USB. | 0 bis 1 | nein | 10 |
| `korg.system.device` | Auf welchem Gerät das Plugin läuft: 0 Hacktribe, 1 roter Sampler (Korg), 2 blauer Synth (Korg). | 0 bis 2 | nein | 26 |
| `korg.system.version` | Version des BLECHTRIBE-Sets als Zahl, 1.5.0 ist 10500; 0, wenn das Set keine Versionsangabe hat. | 0 bis 999999 | nein | 26 |
| `korg.system.limits.ifxTypes` | Wie viele Insert-Effekte die Firmware hat, die Typen 0 bis Anzahl minus 1; ein Effekt-Katalog erhöht sie. | 0 bis 255 | nein | 26 |
| `korg.system.limits.mfxTypes` | Wie viele Master-Effekte die Firmware hat, die Typen 0 bis Anzahl minus 1; ein Effekt-Katalog erhöht sie. | 0 bis 255 | nein | 26 |
| `korg.system.limits.samples` | Wie viele Sample-Slots ein Part wählen kann, 1000 auf dem roten Sampler, 0 auf dem blauen Synth. | 0 bis 1000 | nein | 26 |
| `korg.system.power` | Stromquelle wie oben rechts im Display: 1 Netzteil, 0 Batterie. Nur lesen. | 0 bis 1 | nein | 34 |
| `korg.system.battery` | Ladestand der Batterie wie das Symbol oben rechts: 4 voll, 3, 2, 1 schwach, 0 leer. Am Netzteil ohne Bedeutung. Nur lesen. | 0 bis 4 | nein | 34 |
| `korg.system.powerSave` | 1, solange die Firmware Licht und LEDs für ihren Energiesparmodus dimmt, sonst 0. Nur lesen. | 0 bis 1 | nein | 37 |
| `korg.system.idle` | Stufe von IDLE SAVE: 0 wach, 1 bis 3 gedimmt (nach 2, 3, 4 Minuten), 4 dunkel (nach 5 Minuten). Nur lesen. | 0 bis 4 | nein | 37 |

`powerSave` ist am Netzteil immer 0. Schwach wie das Symbol heißt bei `battery` 1. Den [Test-Modus](../test-modus.md) schaltet nur der Rechner über USB, damit kein Plugin das Gerät bei jedem
Start dunkel lassen kann. Messungen: [Stromquelle und Batterie](../messungen/2026-11-11-plugin-api34-system.md), [Energiesparen](../messungen/2026-11-15-plugin-api37-energie.md).

### `korg.system.keepAwake()`

Startet die 4 Stunden von Auto Power Off neu, wie eine Taste am Gerät.

```js
korg.onEvent("midiIn", (status, data1, data2) => { korg.system.keepAwake(); });
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 10.

Es startet auch die Zeit von IDLE SAVE neu und weckt ein gedimmtes Gerät. Aufrufe wie `korg.pressKey` und `korg.padDown` halten ebenso wach.

<!-- /reference -->

## Verwandt

- Die Seiten am Gerät mit allen Einzelheiten stehen unter [Das Menü BLECH](blech-menu.md).
- Werte des Patterns und der Parts stehen unter [Pattern, Parts und Transport](patterns.md).
