# Alte Plugins

Deutsche Version | [English version](old-calls.en.md) | [Alle Seiten](../plugins.md)

Diese Aufrufe findest du in älteren Plugins. Sie laufen weiter und tun dasselbe wie die Schreibweise rechts. Ein neues Plugin nimmt die rechte:

```js
korg.onEvent("beat", () => {
  korg.parts[3].muted = 1 - korg.parts[3].muted;
});
```

## Listen

<!-- reference -->

**Durch Eigenschaften ersetzt**

| Alte Schreibweise | Heute |
|---|---|
| `korg.read.tempo()` | `korg.tempo` |
| `korg.tempo(tenthsBpm)` | `korg.tempo = 1280` |
| `korg.read.transport()` | `korg.transport` |
| `korg.read.pattern()` | `korg.selectedPattern` |
| `korg.pattern(index)` | `korg.selectedPattern = 4` |
| `korg.read.viewedPattern()` | `korg.viewedPattern` |
| `korg.read.nextPattern()` | `korg.nextPattern` |
| `korg.read.part()` | `korg.selectedPart` |
| `korg.part(part)` | `korg.selectedPart = 3` |
| `korg.read.step(part)` | `korg.parts[i].step` |
| `korg.read.mute(part)` | `korg.parts[i].muted` |
| `korg.mute(part, muted)` | `korg.parts[i].muted = 1` |
| `korg.read.knob(index)` | `korg.knobs[i]` |
| `korg.led(index, level)` | `korg.leds[i] = 255` |
| `korg.store.set(slot, value)` | `korg.store[i] = 5` |
| `korg.read.popups()` | `korg.display.popups` |
| `korg.display.popups(on)` | `korg.display.popups = 0` |

**Veraltet**

| Alte Schreibweise | Heute | Ab API |
|---|---|---|
| `korg.read.chainMode` | `korg.global.chainMode` | 35 |
| `korg.chainMode` | `korg.global.chainMode` | 35 |
| `korg.current.*` | `korg.pattern.current.*` | 35 |

<!-- /reference -->

## Gut zu wissen

- **Der übersetzte Code ist gleich.** Du kannst ein altes Plugin umschreiben, ohne dass sich am Gerät etwas ändert.
- **Veraltete Namen markiert der Editor als Warnung** und nennt den Ersatz. Das Plugin läuft trotzdem.
- **`korg.pattern.current` braucht API 21,** `korg.global.chainMode` API 20. Wer für eine ältere Firmware schreibt, bleibt bei der alten Form.
- **`korg.get` und `korg.set`** setzt der Editor für Pfade wie `korg.global.metronome` ein. Man schreibt sie nicht selbst.
- **In Schleifen über viele Werte** sind `korg.read.patternValue`, `korg.seq.setPartValue` und `korg.seq.setPatternValue` weiter der richtige Weg,
  siehe [Pattern, Parts und Transport](patterns.md).
