# Old plugins

[Deutsche Version](old-calls.md) | English version | [All pages](../plugins.en.md)

You will find these calls in older plugins. They keep running and do the same as the way on the right. A new plugin uses the one on the right:

```js
korg.onEvent("beat", () => {
  korg.parts[3].muted = 1 - korg.parts[3].muted;
});
```

## Lists

<!-- reference -->

**Replaced by properties**

| Old way | Today |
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

**Deprecated**

| Old way | Today | From API |
|---|---|---|
| `korg.read.chainMode` | `korg.global.chainMode` | 35 |
| `korg.chainMode` | `korg.global.chainMode` | 35 |
| `korg.current.*` | `korg.pattern.current.*` | 35 |

<!-- /reference -->

## Good to know

- **The translated code is the same.** You can rewrite an old plugin without changing anything on the device.
- **The editor marks deprecated names as a warning** and names the replacement. The plugin runs anyway.
- **`korg.pattern.current` needs API 21,** `korg.global.chainMode` API 20. Whoever writes for older firmware stays with the old form.
- **`korg.get` and `korg.set`** are put in by the editor for paths such as `korg.global.metronome`. You do not write them yourself.
- **In loops over many values** `korg.read.patternValue`, `korg.seq.setPartValue` and `korg.seq.setPatternValue` are still the right way, see
  [Patterns, parts and transport](patterns.en.md).
