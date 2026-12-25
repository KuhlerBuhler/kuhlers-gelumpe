# Language and structure

[Deutsche Version](language.md) | English version | [All pages](../plugins.en.md)

A plugin is JavaScript with fewer parts. Variables and handlers stand at the top, then it reacts to events:

```js
korg.app("Counter", "TOOLS");
let count = 0;

function show() {
  korg.display.clear();
  korg.display.number(count, 4, 2);
}

korg.onEvent("open", show);
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) { count += 1; show(); }
});
```

## Structure

- **The body** is everything outside functions. It runs once at the start: create variables, fetch stored values, register handlers and
  menu pages. There are no LEDs and no display there, that is what `ready` is for.
- **Handlers** are registered at the top with `korg.onEvent("event", handler)`, one per event. The handler is an arrow or the name of a
  function and may take fewer values than the event delivers. All of them are under [Events](events.en.md).
- **Handlers count only** once the body has finished without an error.
- **`korg`** is the Electribe. What can be read or set looks like a variable: `korg.tempo = 1280;`, `korg.parts[3].muted = 1;`. What does
  something is a call: `korg.play()`, `korg.display.clear()`. Everything that can be read and set also takes `+=`, `-=`, `++` and the
  other short forms. The index in the brackets must not contain a call then.

## Numbers and text

- **Numbers** are whole 32-bit numbers from `-2147483648` to `2147483647`, hex goes up to `0xFFFFFFFF`. `true` is 1, `false` is 0.
- **Text** stands in quotes, at most 31 characters of ASCII and ä, ö, ü. It can be kept in a variable, compared with `==` and `!=` and
  passed to `korg`. It cannot be joined or split: `korg.display.textNumber` shows a number behind a text.
- **There are no fractions.** Work in smaller units, the way `korg.tempo` counts tenths of a BPM.

## Variables and arrays

- **`let` and `const`** create variables. A `const` with a fixed value needs no memory.
- **Arrays** stand only at the top and have a fixed length of 1 to 65535: `const a = new Array(16);` or `const a = [1, 2, 3];`. They hold
  numbers. `a[i]`, `a[i] = x`, `a[i] += x` and `a.length` work.
- **An index outside the array** ends the plugin with an error.
- **Pictures as arrays are cheap:** a list with only values from 0 to 255 is stored as bytes in the plugin and costs no code.

## Arithmetic

`+ - * / %`, `& | ^ << >> ~`, `== != === !== < <= > >=`, `&& || !` and `? :`. Everything computes in 32 bits and wraps around.

- `/` divides whole numbers and cuts off towards zero: `7 / 2` is 3, `-7 / 2` is -3.
- `%` takes the sign of the first number.
- `>>` keeps the sign. A shift uses the lower 5 bits of the second number.
- `&&` and `||` return one of the two values, as in JavaScript.

## Statements and functions

- **Statements:** assignment (`=`, `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=`), `++` and `--` on their own, `if` and `else`,
  `while`, `for`, `break`, `continue`, `return` and blocks. Each ends with `;`.
- **Functions:** `function name(a, b) { ... }` at the top, with numbers as values and result. Without `return` the result is 0.
- **A function sees** the variables at the top and its own, nothing else.
- **A function does not call itself,** not even through another one.
- **Not included** are objects of your own, `var`, `switch`, `do`, `try`, template strings, `null` and an assignment in the middle of an
  expression.

## When something goes wrong

While you write, the editor underlines the mistake and names line, column and what to do. Before loading, the Electribe checks the
plugin once more.

When a running plugin makes an error, the Electribe switches off only that one. The others keep running. The error stands with its line
at the plugin in the BLECH menu, for example `DIV_ZERO L3`. If the plugin had the display at that moment, it stands there.

| Message | What happened |
|---|---|
| `DIV_ZERO` | Divided by 0 |
| `BOUNDS` | Index outside an array |
| `API_ARG` | A value outside the allowed range, for example `korg.led.TAP = 300` |
| `FUEL` | A loop does not end |
| `TIME` | All handlers of one frame together took too long, see [Time in a frame](events.en.md#time-in-a-frame) |
| `POOL_BUDGET` | The memory of all plugins is full |

All errors are in `data/script/contract.mjs`.

## Limits

| What | Limit |
|---|---|
| Memory of all plugins together | 128 KiB, there is no fixed number of plugins |
| Memory per plugin | its code, 460 bytes of bookkeeping and 4 bytes per variable and array slot |
| Code | 16 KiB |
| One array | 1 to 65535 slots |
| Different texts | 64, 31 characters each |
| Different numbers above 255 or below 0 | 256 |
| Values in one expression | 32 |
| Calls inside calls | 8 |
| Computing per handler | 20000 units, a simple operation costs a few |
| Apps in the menu | 16 |

A plugin that was switched off keeps its memory. The source text in the file does not count.

## For the curious

The editor translates the plugin into [bytecode](../glossary.en.md#bytecode) that a small [VM](../glossary.en.md#vm) in the firmware runs. Structure,
memory and costs are in the [technology of the plugins](../hintergrund/plugin-technik.md) (German).
