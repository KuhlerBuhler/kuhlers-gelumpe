/**
 * What the pages of the plugin reference show, by page id of data/plugin-docs/pages.mjs. Names, ranges, API versions and the
 * places an entry is allowed in come from the contract, the sentence from data/script/describe.mjs; here stands what those
 * do not know: the page, the order, an example and what else is worth knowing. tools/plugin-reference.mjs writes the pages.
 *
 *   call | property | event   the name in the contract, in PROPERTIES or in EVENTS
 *   action                    a call of the object tree (data/script/objects.mjs)
 *   fields                    "pattern" or "part": a table of all its values
 *   leaves                    path prefixes: a table of the object tree below them; `means` names the values of a Global setting
 *   title                     how a plugin writes it, where that differs from the name
 *   example                   a whole plugin, short; test/plugin-reference.test.mjs compiles it
 *   note                      Markdown below the example, German and English
 */
export const REFERENCE = Object.freeze({
  leds: [
    {
      property: "korg.leds[]", title: "korg.led.TAP = 255",
      example: `korg.onEvent("pad", (index, down, velocity) => {
  korg.led.TAP = down ? 255 : 0;
  korg.leds[korg.led.PAD_1_RED + index * 2] = velocity * 2;
});`,
      note: {
        de: `Mit \`korg.led.NAME\` setzt man eine bestimmte LED, mit \`korg.leds[i]\` eine LED, deren Nummer das Plugin ausrechnet.
Rechts vom Gleichheitszeichen und in den Klammern ist \`korg.led.NAME\` die Nummer der LED. Die Liste steht unter
[Alle Namen](names.md).`,
        en: `\`korg.led.NAME\` sets one particular LED, \`korg.leds[i]\` an LED whose number the plugin works out. On the right of the
equals sign and inside the brackets, \`korg.led.NAME\` is the number of the LED. The list is under
[All names](names.en.md).`,
      },
    },
    {
      call: "korg.ledHold",
      example: `korg.app("Lights", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); korg.led.PLAY = 255; });
korg.onEvent("close", () => { korg.ledHold(0); });`,
      note: {
        de: `Mit 1 bleiben Pads, Tasten und die unteren LEDs so, wie das Plugin sie setzt. Mit 0 sendet die Firmware alle LEDs neu. Läuft kein
Plugin mehr, gibt die Laufzeit die LEDs von selbst zurück.`,
        en: `With 1 the pads, keys and bottom LEDs stay the way the plugin sets them. With 0 the firmware sends every LED again. When no
plugin is running any more, the runtime gives the LEDs back on its own.`,
      },
    },
    {
      call: "korg.read.led",
      example: `korg.onEvent("beat", () => {
  korg.led.TAP = korg.read.led(korg.led.PLAY);
});`,
      note: {
        de: "Quelle: [Messung am Arbeitsspeicher](../messungen/2026-10-14-led-zustand-ram.md).",
        en: "Source: [measurement in the memory](../messungen/2026-10-14-led-zustand-ram.md) (German).",
      },
    },
  ],
  events: [
    { event: "ready", example: `korg.onEvent("ready", () => { korg.led.TAP = 255; });` },
    {
      event: "frame",
      example: `let level = 0;
korg.onEvent("frame", () => {
  level = (level + 8) % 256;
  korg.led.TAP = level;
});`,
    },
    {
      event: "buttonPress",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});`,
      note: {
        de: "Die Namen aller Tasten stehen unter [Alle Namen](names.md).",
        en: "The names of all keys are under [All names](names.en.md).",
      },
    },
    {
      event: "buttonRelease",
      example: `korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 0;
});`,
    },
    {
      event: "knob",
      example: `korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.led.TAP = value;
});`,
      note: {
        de: "Dreht jemand schnell, bleibt vom selben Regler nur der letzte Wert im Rahmen übrig.",
        en: "When someone turns fast, only the last value of the same knob is left in a frame.",
      },
    },
    {
      event: "encoder",
      example: `korg.onEvent("encoder", (index, delta) => {
  if (index == 0) korg.led.TAP = delta > 0 ? 255 : 0;
});`,
      note: {
        de: "0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE.",
        en: "0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE.",
      },
    },
    {
      event: "pad",
      example: `korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.led.TAP = velocity * 2;
});`,
    },
    {
      event: "touch",
      example: `let startX = 0;
korg.onEvent("touch", (x, y, first) => {
  if (first) startX = x;
  korg.led.TAP = x > startX ? 255 : 0;
});`,
      note: {
        de: `\`y\` wächst nach oben. Die Taste \`korg.key.TOUCHPAD\` meldet nur, dass ein Finger aufsetzt; die Stelle kommt mit dem \`touch\` danach.
Im Editor und im Emulator geprüft, am Gerät nicht.`,
        en: `\`y\` grows upwards. The key \`korg.key.TOUCHPAD\` only tells that a finger landed; the position comes with the \`touch\` after it.
Checked in the editor and the emulator, not on the device.`,
      },
    },
    {
      event: "step",
      example: `korg.onEvent("step", (step) => {
  korg.led.TAP = step % 4 == 0 ? 255 : 0;
});`,
    },
    { event: "beat", example: `let beats = 0;
korg.onEvent("beat", () => { beats += 1; });` },
    { event: "play", example: `korg.onEvent("play", () => { korg.led.TAP = 255; });` },
    { event: "stop", example: `korg.onEvent("stop", () => { korg.led.TAP = 0; });` },
    { event: "rec", example: `korg.onEvent("rec", () => { korg.led.TAP = 80; });` },
    {
      event: "patternChange",
      example: `let changes = 0;
korg.onEvent("patternChange", (index) => { changes += 1; });`,
      note: {
        de: `Das Ereignis folgt der am Rad gewählten Nummer. Es kommt deshalb auch, wenn jemand nur blättert oder mit EXIT zurückgeht und das
spielende Pattern dasselbe bleibt. Was als Nächstes spielt, steht in \`korg.nextPattern\`.`,
        en: `The event follows the number selected with the dial. It therefore also comes when someone only browses, or goes back with EXIT, while
the playing pattern stays the same. What plays next is in \`korg.nextPattern\`.`,
      },
    },
    {
      event: "partChange",
      example: `korg.onEvent("partChange", (part) => {
  korg.led.TAP = part == 0 ? 255 : 0;
});`,
    },
    {
      event: "mute",
      example: `korg.onEvent("mute", (part, muted) => {
  if (part == 0) korg.led.TAP = muted ? 0 : 255;
});`,
    },
    {
      event: "tempo",
      example: `korg.onEvent("tempo", (tenthsBpm) => {
  korg.led.TAP = tenthsBpm > 1400 ? 255 : 0;
});`,
      note: {
        de: "Es kommt auch, wenn ein Pattern sein eigenes Tempo mitbringt oder ein Plugin `korg.tempo` setzt.",
        en: "It also comes when a pattern brings its own tempo or a plugin sets `korg.tempo`.",
      },
    },
    {
      event: "touchpadMode",
      example: `korg.onEvent("touchpadMode", (mode) => {
  korg.led.TAP = mode == 2 ? 255 : 0;
});`,
    },
    {
      event: "padMode",
      example: `korg.onEvent("padMode", (mode) => {
  korg.led.TAP = mode == 4 ? 255 : 0;
});`,
    },
    {
      event: "screen",
      example: `korg.onEvent("screen", (number) => {
  korg.led.TAP = number == 1 ? 0 : 255;
});`,
    },
    {
      event: "write",
      example: `let lastSaved = -1;
korg.onEvent("write", (pattern) => { lastSaved = pattern; });`,
      note: {
        de: "Es kommt, bevor die Firmware schreibt, auch bei EXIT + WRITE und bei `korg.pattern.write()`.",
        en: "It comes before the firmware writes, also with EXIT + WRITE and with `korg.pattern.write()`.",
      },
    },
    {
      event: "midiIn",
      example: `korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0x90 && data2 > 0) korg.led.TAP = data2 * 2;
});`,
      note: {
        de: `Kommt über DIN und USB, auf jedem Kanal und vor dem MIDI RECEIVE FILTER. Die Firmware bekommt die Nachricht danach auch, außer ein Plugin
hält ihren Typ mit \`korg.midi.hold\`. Clock, SysEx und Echtzeitnachrichten kommen nicht.`,
        en: `Comes over DIN and USB, on every channel and before the MIDI RECEIVE FILTER. The firmware gets the message afterwards too, unless a plugin
holds its type with \`korg.midi.hold\`. Clock, SysEx and realtime messages do not come.`,
      },
    },
    {
      event: "idle",
      example: `let awake = 1;
korg.onEvent("idle", (stage) => { awake = stage == 0; });`,
    },
    {
      event: "save",
      example: `let saves = 0;
korg.onEvent("save", () => { saves += 1; });`,
      note: {
        de: `Kommt bei WRITE in GLOBAL PARAMETERS und beim Ausschalten. Ein Plugin kann hier nichts anzeigen und nichts mehr auf die Karte schreiben. Werte, die
bleiben sollen, speichert man mit \`korg.store.save()\` in einem anderen Ereignis.`,
        en: `Comes with WRITE in GLOBAL PARAMETERS and at power-off. A plugin can show nothing here and write nothing to the card. Values that are meant to stay
are saved with \`korg.store.save()\` in another event.`,
      },
    },
    {
      event: "menu",
      example: `let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});`,
    },
    {
      event: "open",
      example: `korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });`,
    },
    {
      event: "close",
      example: `korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); });
korg.onEvent("close", () => { korg.ledHold(0); });`,
      note: {
        de: "Ein Plugin, das das Display mit `korg.display.take()` genommen hat, bekommt `close` ebenfalls, wenn EXIT es ihm nimmt.",
        en: "A plugin that took the display with `korg.display.take()` gets `close` as well when EXIT takes it away.",
      },
    },
  ],
  timers: [
    {
      call: "korg.after",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.led.TAP = 255;
  korg.after(1000, () => { korg.led.TAP = 0; });
});`,
    },
    {
      call: "korg.every",
      example: `let on = 0;
function blink() {
  on = 1 - on;
  korg.led.TAP = on * 255;
}
korg.onEvent("ready", () => { korg.every(500, blink); });`,
      note: {
        de: "Der Abstand bleibt fest: läuft ein Aufruf einen Rahmen später, verschiebt das den nächsten nicht.",
        en: "The spacing stays fixed: a call that runs one frame late does not move the next one.",
      },
    },
    {
      call: "korg.afterSteps",
      example: `korg.onEvent("play", () => {
  korg.afterSteps(16, () => { korg.parts[0].muted = 1; });
});`,
      note: {
        de: "Bei STOP steht der Zähler, bei PLAY zählt er weiter. Die Funktion läuft im selben Rahmen wie das Ereignis `step`, direkt danach.",
        en: "At STOP the counter stands still, at PLAY it counts on. The function runs in the same frame as the event `step`, right after it.",
      },
    },
    {
      call: "korg.cancel",
      example: `let timer = -1;
korg.onEvent("play", () => { timer = korg.afterSteps(16, () => { korg.parts[0].muted = 1; }); });
korg.onEvent("stop", () => { korg.cancel(timer); });`,
    },
    {
      call: "korg.millis",
      example: `let last = 0;
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const now = korg.millis();
  if (now - last < 300) korg.led.TAP = 255;
  last = now;
});`,
    },
  ],
  display: [
    {
      call: "korg.app",
      example: `korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });`,
      note: {
        de: `\`group\` ist \`"GAMES"\` oder \`"TOOLS"\`, der Name hat 1 bis 15 Zeichen ohne Umlaute. Es passen 16 Apps ins Menü. Sind alle Plätze belegt, ist
das Ergebnis -1: das Plugin läuft und steht in der Plugin-Liste, hat aber keinen Eintrag unter GAMES oder TOOLS.`,
        en: `\`group\` is \`"GAMES"\` or \`"TOOLS"\`, the name has 1 to 15 plain ASCII characters. The menu holds 16 apps. When every place is taken the
result is -1: the plugin runs and is in the plugin list but has no entry under GAMES or TOOLS.`,
      },
    },
    {
      call: "korg.display.clear",
      example: `korg.app("Beat", "TOOLS");
korg.onEvent("beat", () => {
  korg.display.clear();
  korg.display.number(korg.parts[0].step, 4, 2);
});`,
    },
    {
      call: "korg.display.text",
      example: `korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });`,
      note: {
        de: "Ein Zeichen ist 5 Pixel breit und 7 hoch, das nächste beginnt 6 Pixel weiter. Was über den Rand reicht, wird abgeschnitten.",
        en: "A character is 5 pixels wide and 7 high, the next one starts 6 pixels further on. What reaches past the edge is cut off.",
      },
    },
    {
      call: "korg.display.number",
      example: `korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.number(korg.tempo / 10, 4, 2); });`,
    },
    {
      call: "korg.display.textNumber",
      example: `korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.textNumber("BPM ", korg.tempo / 10, 4, 2); });`,
    },
    {
      call: "korg.display.chars",
      example: `const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});`,
      note: {
        de: "Damit zeigt man Texte, die das Plugin liest, etwa den Namen eines Patterns oder eines Samples.",
        en: "It shows texts the plugin reads, such as the name of a pattern or a sample.",
      },
    },
    {
      call: "korg.display.pixel",
      example: `korg.app("Scope", "TOOLS");
let x = 0;
korg.onEvent("frame", () => {
  korg.display.pixel(x, 63 - korg.audio.level(0) / 4, 1);
  x = (x + 1) % 128;
});`,
    },
    {
      call: "korg.display.rect",
      example: `korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});`,
    },
    {
      call: "korg.display.clearRect",
      example: `korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clearRect(4, 20, 86, 10);
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});`,
    },
    {
      call: "korg.display.bitmap",
      example: `const face = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
korg.app("Smile", "TOOLS");
korg.onEvent("open", () => { korg.display.bitmap(face, 10, 5, 8); });`,
      note: {
        de: `Ist das Feld länger als \`width\`, folgt unter dem ersten Streifen der nächste, jeder 8 Pixel hoch. Gelöscht wird nichts, dafür ruft man vorher
\`korg.display.clearRect\`. Ein Aufruf kostet 15 Einheiten und 3 für jeden Platz des Felds, siehe [Grenzen](language.md#grenzen).`,
        en: `When the array is longer than \`width\`, the next strip follows below the first, each 8 pixels high. Nothing is cleared, for that call
\`korg.display.clearRect\` first. A call costs 15 units and 3 for each slot of the array, see [Limits](language.en.md#limits).`,
      },
    },
    {
      call: "korg.display.take",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PLAY && korg.display.take()) korg.display.text("PLAY", 4, 2);
});
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.PLAY) korg.display.release();
});`,
      note: {
        de: `Es klappt nur auf dem Hauptbildschirm und solange niemand sonst das Display hat. Eine App ruft es nicht, sie bekommt das Display beim Öffnen. Eine
Taste, die dabei gehalten ist, bleibt bei der Firmware, ihr Loslassen kommt dort an (gemessen im Emulator auf Hacktribe, rot und blau).`,
        en: `It works only on the main screen and while nobody else has the display. An app does not call it, it gets the display when it opens. A key that
is held at that moment stays with the firmware, its release arrives there (measured in the emulator on Hacktribe, red and blue).`,
      },
    },
    {
      call: "korg.display.release",
      example: `korg.onEvent("beat", () => {
  if (korg.display.take()) korg.display.text("BEAT", 4, 2);
  korg.after(200, () => { korg.display.release(); });
});`,
      note: {
        de: "`korg.passKeys` und `korg.padHold` bleiben dabei, wie sie sind. EXIT dagegen setzt beide zurück.",
        en: "`korg.passKeys` and `korg.padHold` stay the way they are. EXIT, in contrast, resets both.",
      },
    },
    {
      call: "korg.display.popup.begin",
      example: `korg.onEvent("tempo", (tenthsBpm) => {
  korg.display.popup.begin();
  korg.display.textNumber("Tempo ", tenthsBpm / 10, 6, 26);
  korg.display.popup.show();
});`,
      note: {
        de: "Nur für Plugins ohne App. Sichtbar ist der Bereich x 2 bis 125 und y 14 bis 47, was außerhalb liegt, fällt weg.",
        en: "Only for plugins without an app. The area x 2 to 125 and y 14 to 47 is visible, anything outside is dropped.",
      },
    },
    {
      call: "korg.display.popup.timeout",
      example: `korg.onEvent("stop", () => {
  korg.display.popup.begin();
  korg.display.popup.timeout(5000);
  korg.display.text("Stopped", 6, 26);
  korg.display.popup.show();
});`,
    },
    {
      call: "korg.display.popup.show",
      example: `korg.onEvent("rec", () => {
  korg.display.popup.begin();
  korg.display.text("Recording", 6, 26);
  korg.display.popup.show();
});`,
      note: {
        de: "Es gibt immer nur ein Fenster: ein neues ersetzt das alte, egal ob es von der Firmware oder einem anderen Plugin kam.",
        en: "There is only ever one window: a new one replaces the old one, whether it came from the firmware or another plugin.",
      },
    },
    {
      property: "korg.display.popups", title: "korg.display.popups = 0",
      example: `korg.onEvent("ready", () => { korg.display.popups = 0; });
korg.onEvent("step", (step) => { korg.parts[korg.selectedPart % 16].cutoff = step * 2; });`,
      note: {
        de: `Es gilt für das Parameterfenster beim Setzen von Part-Werten und für das Schreibfenster von \`korg.pattern.write()\`, und nur für die Aufrufe dieses Plugins.
\`korg.knob\` öffnet das Fenster weiter, weil es den Regler selbst spielt.`,
        en: `It covers the parameter window when part values are set and the write window of \`korg.pattern.write()\`, and only the calls of this plugin.
\`korg.knob\` still opens the window because it plays the knob itself.`,
      },
    },
    {
      call: "korg.backlight",
      example: `korg.onEvent("play", () => { korg.backlight(1, 0, 0); });
korg.onEvent("stop", () => { korg.backlight(1, 1, 1); });`,
      note: {
        de: `Die Firmware überschreibt die Farbe laufend, wenn sie auf Batterie mit POWER SAVE MODE Auto dimmt oder wenn im Menü eine Mischfarbe eingestellt ist. Eine feste Farbe setzt
man über [die Einstellungen](settings.md).`,
        en: `The firmware keeps overwriting the colour while it dims on battery with POWER SAVE MODE Auto, or when a mixed colour is set in the menu. A lasting colour is set
through [the settings](settings.en.md).`,
      },
    },
  ],
  controls: [
    {
      property: "korg.knobs[]", title: "korg.knobs.LEVEL",
      example: `korg.onEvent("step", () => { korg.led.TAP = korg.knobs.LEVEL; });`,
      note: {
        de: "Mit Namen liest man einen bestimmten Regler, mit `korg.knobs[i]` einen, dessen Nummer das Plugin ausrechnet. Die Namen stehen unter [Alle Namen](names.md).",
        en: "A name reads one particular knob, `korg.knobs[i]` one whose number the plugin works out. The names are under [All names](names.en.md).",
      },
    },
    {
      call: "korg.keyHold",
      example: `korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});`,
    },
    {
      call: "korg.keyMask",
      example: `korg.onEvent("ready", () => {
  korg.keyMask((1 << korg.key.TAP) | (1 << korg.key.PLAY), 0);
});`,
      note: {
        de: "Ein Aufruf setzt alle Tasten dieses Plugins auf einmal. Andere Plugins bleiben unberührt.",
        en: "One call sets every key of this plugin at once. Other plugins are not touched.",
      },
    },
    {
      call: "korg.passKeys",
      example: `korg.app("Mixer", "TOOLS");
korg.onEvent("open", () => { korg.passKeys(korg.key.PART_MUTE, 1); });`,
      note: {
        de: "Das Plugin bekommt die Taste in beiden Fällen. EXIT schließt die App immer. In Build Mode erreichen MENU und WRITE die Firmware nie.",
        en: "The plugin gets the key in both cases. EXIT always closes the app. In Build Mode MENU and WRITE never reach the firmware.",
      },
    },
    {
      call: "korg.padHold",
      example: `korg.app("Drums", "GAMES");
korg.onEvent("open", () => { korg.padHold(1); });
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.display.number(index + 1, 4, 2);
});`,
      note: {
        de: "Schließt eine App, gibt die Laufzeit die Pads aller Plugins zurück.",
        en: "When an app closes, the runtime gives back the pads of every plugin.",
      },
    },
    {
      call: "korg.knobHold",
      example: `korg.onEvent("ready", () => { korg.knobHold(korg.knobs.LEVEL, 1); });
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.knob(index, value / 2);
});`,
      note: {
        de: "Der Parameter bleibt stehen, das Plugin bekommt `knob` weiter. Schließt eine App, bleiben ihre Regler gehalten, bis sie sie zurückgibt.",
        en: "The parameter stays where it is, the plugin still gets `knob`. When an app closes, its knobs stay held until it gives them back.",
      },
    },
    {
      call: "korg.remapKey",
      example: `korg.remapKey(korg.key.PART_ERASE, korg.key.TAP);`,
      note: {
        de: "Es gilt eine Umlegung je Taste für alle Plugins, die letzte zählt.",
        en: "One mapping per key holds for all plugins, the last one counts.",
      },
    },
    {
      call: "korg.touchLockX",
      example: `korg.onEvent("ready", () => { korg.touchLockX(64); });`,
      note: {
        de: `In Master FX und Touch Scale rechnet die Firmware in Schritten von 2 und rundet \`x\` auf gerade ab, in Gate Arp gilt es genau. Aus einer Berührung \`r\`
wird \`x = r >> 3\`. Gilt ab der nächsten Berührung und außerhalb des Menüs BLECH. Im Emulator gemessen auf Hacktribe, rot und blau; am Gerät nicht.`,
        en: `In Master FX and Touch Scale the firmware works in steps of 2 and rounds \`x\` down to even, in Gate Arp it holds exactly. A touch \`r\` becomes
\`x = r >> 3\`. It applies from the next touch and outside the BLECH menu. Measured in the emulator on Hacktribe, red and blue; not on the device.`,
      },
    },
    {
      call: "korg.touchLockY",
      example: `korg.onEvent("ready", () => { korg.touchLockY(100); });`,
      note: {
        de: "In Master FX rundet die Firmware `y` auf gerade ab, in Touch Scale und Gate Arp gilt es genau. Mit `korg.touchLockX` zusammen sind beide fest.",
        en: "In Master FX the firmware rounds `y` down to even, in Touch Scale and Gate Arp it holds exactly. Together with `korg.touchLockX` both are fixed.",
      },
    },
    {
      call: "korg.pressKey",
      example: `korg.onEvent("rec", () => {
  korg.pressKey(korg.key.TAP);
});`,
      note: {
        de: "Ein zweiter Druck, bevor das Loslassen hinaus ist, entfällt.",
        en: "A second press before the release has gone out is dropped.",
      },
    },
    {
      call: "korg.keyDown",
      example: `korg.onEvent("beat", () => {
  korg.keyDown(korg.key.SHIFT);
  korg.pressKey(korg.key.TAP);
  korg.after(80, () => { korg.keyUp(korg.key.SHIFT); });
});`,
    },
    {
      call: "korg.keyUp",
      example: `korg.onEvent("play", () => { korg.keyDown(korg.key.SHIFT); });
korg.onEvent("stop", () => { korg.keyUp(korg.key.SHIFT); });`,
    },
    {
      call: "korg.padDown",
      example: `korg.onEvent("beat", () => {
  korg.padDown(0, 100);
  korg.after(80, () => { korg.padUp(0); });
});`,
      note: {
        de: `Was das Pad tut, hängt wie beim Finger vom Pad-Modus ab: TRIGGER spielt und wählt den Part, SEQUENCER schaltet den Step, KEYBOARD und CHORD spielen Noten.`,
        en: `As with a finger, what the pad does depends on the pad mode: TRIGGER plays and selects the part, SEQUENCER switches the step, KEYBOARD and CHORD play notes.`,
      },
    },
    {
      call: "korg.padUp",
      example: `korg.onEvent("play", () => { korg.padDown(3, 127); });
korg.onEvent("stop", () => { korg.padUp(3); });`,
    },
    {
      call: "korg.knob",
      example: `korg.onEvent("step", (step) => {
  korg.knob(korg.knobs.RESONANCE, step * 4);
});`,
      note: {
        de: `Pattern, Anzeige, LEDs und MIDI ändern sich wie beim echten Regler (im Emulator gemessen auf Hacktribe, rot und blau,
[Messung](../messungen/2026-11-08-plugin-api25-panel-calls.md)). \`korg.knobs\` zeigt weiter die Stellung des echten Reglers.`,
        en: `Pattern, display, LEDs and MIDI change as with the real knob (measured in the emulator on Hacktribe, red and blue,
[measurement](../messungen/2026-11-08-plugin-api25-panel-calls.md), German). \`korg.knobs\` still shows where the real knob is.`,
      },
    },
    {
      call: "korg.encoder",
      example: `korg.onEvent("beat", () => { korg.encoder(2, 1); });`,
      note: {
        de: "0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE. Mit gedrücktem SHIFT wirkt er wie SHIFT und Drehen.",
        en: "0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE. With SHIFT pressed it acts like SHIFT and turning.",
      },
    },
    {
      call: "korg.touch",
      example: `korg.onEvent("step", (step) => { korg.touch(step * 16, 512); });
korg.onEvent("stop", () => { korg.touch(-1, 0); });`,
      note: {
        de: "Der erste Aufruf setzt den Finger auf, jeder weitere bewegt ihn. Kein Plugin bekommt dafür `touch`.",
        en: "The first call puts the finger down, each further one moves it. No plugin gets `touch` for it.",
      },
    },
    {
      property: "korg.touchpad.mode",
      example: `korg.onEvent("play", () => { korg.touchpad.mode = 2; });`,
      note: {
        de: `Mit MFX 2 an gibt GATE ARP den Wert 3, TOUCH SCALE 4, MASTER FX 2 und SHIFT + TOUCH SCALE 1, 0 ist dann nicht erreichbar. Ein Modus, den kein
Druck erreicht, bleibt, wie er ist.`,
        en: `With MFX 2 on, GATE ARP gives 3, TOUCH SCALE 4, MASTER FX 2 and SHIFT + TOUCH SCALE 1, 0 cannot be reached then. A mode no press can reach
leaves everything as it is.`,
      },
    },
    {
      property: "korg.pads.mode",
      example: `korg.onEvent("beat", () => {
  korg.led.TAP = korg.pads.mode == 4 ? 255 : 0;
});`,
    },
    {
      property: "korg.pads.bar",
      example: `korg.onEvent("pad", (index, down, velocity) => {
  if (down && korg.pads.mode == 4) korg.led.TAP = (korg.pads.bar * 16 + index) * 4;
});`,
    },
    {
      property: "korg.screen",
      example: `korg.onEvent("beat", () => {
  korg.led.TAP = korg.screen == 1 ? 255 : 0;
});`,
      note: {
        de: "Weitere Nummern: 21 Part Util, 37 Sample. Alle stehen in der [Messung](../messungen/2026-11-11-plugin-api29-state-events.md).",
        en: "More numbers: 21 Part Util, 37 Sample. All of them are in the [measurement](../messungen/2026-11-11-plugin-api29-state-events.md) (German).",
      },
    },
  ],
  patterns: [
    {
      property: "korg.tempo",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.tempo += 10;
});`,
    },
    {
      property: "korg.transport",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.transport == 1) korg.led.TAP = 255;
});`,
    },
    { call: "korg.play", example: `korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.play();
});` },
    { call: "korg.stop", example: `korg.onEvent("pad", (index, down, velocity) => {
  if (index == 1 && down) korg.stop();
});` },
    {
      property: "korg.selectedPattern",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPattern = (korg.selectedPattern + 1) % 250;
});`,
    },
    {
      property: "korg.viewedPattern",
      example: `const name = new Array(16);
korg.app("Viewed", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, korg.viewedPattern);
  korg.display.chars(name, 4, 2, 16);
});`,
    },
    {
      property: "korg.nextPattern",
      example: `korg.onEvent("beat", () => {
  korg.led.TAP = korg.nextPattern >= 0 ? 255 : 0;
});`,
      note: {
        de: "Blättern allein zählt nicht, erst MENU bestätigt. Ist PATTERN CONFIRM aus, bleibt der Wert -1.",
        en: "Browsing alone does not count, MENU confirms. With PATTERN CONFIRM off the value stays -1.",
      },
    },
    {
      property: "korg.selectedPart",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPart = (korg.selectedPart + 1) % 16;
});`,
    },
    {
      property: "korg.parts[].step",
      example: `korg.onEvent("step", () => {
  korg.led.TAP = korg.parts[3].step == 0 ? 255 : 0;
});`,
    },
    {
      property: "korg.parts[].muted",
      example: `korg.onEvent("step", (step) => {
  korg.parts[3].muted = step >= 32 ? 1 : 0;
});`,
    },
    {
      fields: "part", title: "korg.parts[i].cutoff",
      example: `korg.onEvent("step", (step) => {
  korg.parts[0].cutoff = step * 2;
  korg.parts[0].pan = step % 2 ? 40 : -40;
});`,
      note: {
        de: `Gelesen und gesetzt wird der Part im Pattern, das gerade läuft, \`i\` geht von 0 bis 15. Ein gesetzter Wert geht denselben Weg wie das Bedienelement:
Klang, LEDs und der MIDI-CC folgen, und beim gewählten Part öffnet sich das Fenster, solange \`korg.display.popups\` 1 ist. Ein Wert außerhalb
des Bereichs wird auf die nächste Grenze gesetzt.

- \`sample\`: nur ein Slot, bei dem auch der Regler SAMPLE stehen bleibt. Auf der blauen Electribe gibt es keine Samples, dort ändert sich nichts.
- \`ifxType\` und \`mfxType\`: wie viele Effekte es gibt, steht in \`korg.system.limits.ifxTypes\` und \`korg.system.limits.mfxTypes\`.
- \`motionMode\` auf 0 schaltet die Motion Sequence des Parts aus, die Aufnahme bleibt. Der alte Wert schaltet sie wieder ein.

Im Emulator geprüft auf Hacktribe, rot und blau, am Gerät nicht: [API 21](../messungen/2026-11-06-plugin-api21-pattern-parts.md),
[API 23](../messungen/2026-11-07-plugin-api23-part-writes.md), [API 24](../messungen/2026-11-08-plugin-api24-part-cc.md),
[Klangerzeugung](../messungen/2026-11-09-plugin-part-dsp.md).`,
        en: `The part in the pattern that is playing is read and set, \`i\` goes from 0 to 15. A value that is set takes the same way as the control:
sound, LEDs and the MIDI CC follow, and for the selected part the window opens while \`korg.display.popups\` is 1. A value outside its
range is set to the nearest limit.

- \`sample\`: only a slot the SAMPLE knob stops on as well. The blue Electribe has no samples, nothing changes there.
- \`ifxType\` and \`mfxType\`: how many effects there are is in \`korg.system.limits.ifxTypes\` and \`korg.system.limits.mfxTypes\`.
- \`motionMode\` at 0 switches the motion sequence of the part off, the recording stays. The old value switches it on again.

Checked in the emulator on Hacktribe, red and blue, not on the device: [API 21](../messungen/2026-11-06-plugin-api21-pattern-parts.md),
[API 23](../messungen/2026-11-07-plugin-api23-part-writes.md), [API 24](../messungen/2026-11-08-plugin-api24-part-cc.md),
[sound engine](../messungen/2026-11-09-plugin-part-dsp.md) (German).`,
      },
    },
    {
      fields: "pattern", title: "korg.pattern.current.level",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.pattern.current.level = 100;
});`,
      note: {
        de: `Das ist das Pattern, das gerade läuft, mit ungespeicherten Änderungen. \`korg.pattern.current\` gibt es ab API 21. Ein gesetzter Wert steht danach so im
Pattern, wie ihn das Menü schreibt, und bleibt mit WRITE.

- \`mfxHold\` drückt die Taste MFX HOLD, wenn der Wert sich ändert. Er steht erst nach dem nächsten Bild im Pattern.
- \`mfxPadX\` und \`mfxPadY\` senden auch den MIDI-CC des Touchpads auf dem globalen Kanal.
- \`mfx2Type\` lässt sich nur setzen, wenn MFX 2 im Menü an ist.
- \`mfxType\` geht auf der blauen Electribe nur bis 31.

Im Emulator geprüft auf Hacktribe, rot und blau, am Gerät nicht: [Messung](../messungen/2026-11-03-plugin-api15.md).`,
        en: `This is the pattern that is playing, with unsaved changes. \`korg.pattern.current\` exists from API 21. A value that is set is then in the pattern the way
the menu writes it, and WRITE keeps it.

- \`mfxHold\` presses the MFX HOLD key when the value changes. It is in the pattern only after the next picture.
- \`mfxPadX\` and \`mfxPadY\` also send the touchpad's MIDI CC on the global channel.
- \`mfx2Type\` can be set only while MFX 2 is on in the menu.
- \`mfxType\` goes only up to 31 on the blue Electribe.

Checked in the emulator on Hacktribe, red and blue, not on the device: [measurement](../messungen/2026-11-03-plugin-api15.md) (German).`,
      },
    },
    {
      property: "korg.patterns[].tempo",
      example: `korg.app("Tempos", "TOOLS");
korg.onEvent("open", () => {
  for (let i = 0; i < 6; i++) korg.display.number(korg.patterns[i].tempo / 10, 4, 2 + i * 10);
});`,
      note: {
        de: "Alle Namen aus der Liste oben gehen auch hier: `korg.patterns[i].key`, `korg.patterns[i].chainTo`. Gelesen wird das Pattern, wie es gespeichert ist.",
        en: "Every name of the list above works here too: `korg.patterns[i].key`, `korg.patterns[i].chainTo`. The pattern is read as it is saved.",
      },
    },
    {
      call: "korg.read.patternName",
      example: `const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});`,
    },
    {
      call: "korg.pattern.write",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.display.popups = 0;
  korg.pattern.write();
});`,
      note: {
        de: "Mit `korg.display.popups = 0` speichert es ohne das Fenster der Firmware. Es gibt 0 zurück, solange das vorige Speichern noch läuft.",
        en: "With `korg.display.popups = 0` it saves without the firmware's window. It returns 0 while the previous save is still running.",
      },
    },
    {
      call: "korg.part.copy",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.part.copy(4, 0, korg.selectedPart % 16);
});`,
      note: {
        de: `Ist \`pattern\` das gewählte Pattern, kommt der Part mit seinen ungespeicherten Änderungen. Im Emulator gemessen
([Messung](../messungen/2026-10-30-vorschau-part-reinholen.md)).`,
        en: `When \`pattern\` is the selected pattern, the part comes with its unsaved changes. Measured in the emulator
([measurement](../messungen/2026-10-30-vorschau-part-reinholen.md), German).`,
      },
    },
    {
      call: "korg.read.patternValue",
      example: `const saved = new Array(28);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 28; i++) saved[i] = korg.read.patternValue(-1, 0, i);
});`,
      note: {
        de: "Für Schleifen über viele Werte. `field` ist die Nummer aus den Listen oben. Mit `part` -1 liest es einen Wert des Patterns, mit `pattern` -1 das laufende.",
        en: "For loops over many values. `field` is the number from the lists above. With `part` -1 it reads a value of the pattern, with `pattern` -1 the playing one.",
      },
    },
    {
      call: "korg.seq.setPartValue",
      example: `const fields = [2, 3, 8, 9];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 4; i++) korg.seq.setPartValue(1, fields[i], korg.read.patternValue(-1, 0, fields[i]));
});`,
    },
    {
      call: "korg.seq.setPatternValue",
      example: `const fields = [1, 4, 5];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 3; i++) korg.seq.setPatternValue(fields[i], korg.read.patternValue(0, -1, fields[i]));
});`,
    },
  ],
  steps: [
    {
      call: "korg.seq.setStep",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let step = 0; step < 16; step += 4) korg.seq.setStep(0, step, 48, 100);
});`,
      note: {
        de: `Die Note kommt auf den ersten der vier Notenplätze, die anderen werden leer. Hat der Step davor ein TIE, klingt die Note weiter statt neu
anzuschlagen ([Messung](../messungen/2026-11-06-step-trigger.md)). Setze deshalb das Gate des Steps davor zuerst.`,
        en: `The note goes to the first of the four note slots, the others become empty. When the step before has a TIE, the note sounds on instead of starting
again ([measurement](../messungen/2026-11-06-step-trigger.md), German). So set the gate of the step before first.`,
      },
    },
    {
      call: "korg.seq.setGate",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.seq.setStep(0, 0, 48, 100);
  korg.seq.setGate(0, 0, 127);
});`,
      note: { de: "96 ist ein ganzer Step, jeder Wert darüber ist ein TIE.", en: "96 is a whole step, every value above it is a TIE." },
    },
    {
      call: "korg.seq.clearPart",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.seq.clearPart(korg.selectedPart);
});`,
      note: { de: "Noten, Gates und Velocity bleiben stehen, nur an ist kein Step mehr.", en: "Notes, gates and velocity stay, only no step is on any more." },
    },
    {
      call: "korg.seq.getOn",
      example: `korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getOn(0, step) ? 255 : 0;
});`,
    },
    {
      call: "korg.seq.getNote",
      example: `korg.onEvent("step", (step) => {
  if (korg.seq.getOn(0, step)) korg.led.TAP = korg.seq.getNote(0, step, 0) * 2;
});`,
    },
    {
      call: "korg.seq.getGate",
      example: `korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getGate(0, step) > 96 ? 255 : 0;
});`,
      note: { de: "Der Sequencer spielt jeden Wert über 96 als TIE.", en: "The sequencer plays every value above 96 as a TIE." },
    },
    {
      call: "korg.seq.getVelocity",
      example: `korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getVelocity(0, step) * 2;
});`,
    },
    {
      call: "korg.seq.writeSteps",
      example: `const steps = new Array(192);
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
});`,
      note: {
        de: "Die vier Notenplätze tragen die MIDI-Note plus 1, 0 ist leer. Es schreibt so viele ganze Steps, wie das Feld hat, höchstens bis Step 63.",
        en: "The four note slots hold the MIDI note plus 1, 0 is empty. It writes as many whole steps as the array holds, at most up to step 63.",
      },
    },
    {
      call: "korg.read.patternBytes",
      example: `const steps = new Array(768);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, 0, 0);
});`,
      note: {
        de: `Ein Pattern hat 16384 Byte. Part \`p\` beginnt bei 2048 + 816 × \`p\`, sein Step \`s\` 48 + 12 × \`s\` dahinter. Alle Stellen stehen in
\`data/map/pattern.mjs\`.`,
        en: `A pattern has 16384 bytes. Part \`p\` starts at 2048 + 816 × \`p\`, its step \`s\` 48 + 12 × \`s\` behind that. Every place is in
\`data/map/pattern.mjs\`.`,
      },
    },
    {
      property: "korg.motion.enabled",
      example: `korg.onEvent("beat", () => { korg.led.TAP = korg.motion.enabled * 255; });`,
      note: {
        de: "Für jeden Part einzeln geht es mit `korg.parts[i].motionMode`, auch ohne den Patch.",
        en: "For each part on its own there is `korg.parts[i].motionMode`, also without the patch.",
      },
    },
    {
      call: "korg.motion.lane",
      example: `let used = 0;
korg.onEvent("patternChange", (index) => {
  used = 0;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) > 0) used += 1;
});`,
      note: {
        de: "Bei REC belegt die Firmware die nächste freie Spur. Quelle: [Messung](../messungen/2026-11-11-plugin-api28-motion.md) im Emulator auf Hacktribe, rot und blau.",
        en: "At REC the firmware takes the next free lane. Source: [measurement](../messungen/2026-11-11-plugin-api28-motion.md) in the emulator on Hacktribe, red and blue (German).",
      },
    },
    {
      call: "korg.motion.destination",
      example: `let levelLane = -1;
korg.onEvent("patternChange", (index) => {
  levelLane = -1;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) == 1 && korg.motion.destination(i) == 10) levelLane = i;
});`,
    },
    {
      call: "korg.motion.value",
      example: `korg.onEvent("step", (step) => {
  const value = korg.motion.value(0, step);
  if (value >= 0) korg.led.TAP = value * 2;
});`,
      note: {
        de: "Die Firmware hält Regler halbiert: ein Regler auf 200 liest sich als 100.",
        en: "The firmware keeps knobs halved: a knob at 200 reads as 100.",
      },
    },
    {
      call: "korg.motion.setValue",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP || korg.motion.lane(0) == 0) return;
  for (let step = 0; step < 64; step++) korg.motion.setValue(0, step, step * 2);
});`,
    },
    {
      call: "korg.motion.output",
      example: `korg.onEvent("frame", () => {
  const now = korg.motion.output(0);
  korg.led.TAP = now < 0 ? 0 : now * 2;
});`,
    },
    {
      call: "korg.motion.clearLane",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearLane(0);
});`,
    },
    {
      call: "korg.motion.clearPart",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.motion.clearPart(korg.selectedPart);
});`,
    },
    {
      call: "korg.motion.clearMfx",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearMfx();
});`,
    },
  ],
  midi: [
    {
      call: "korg.midi.cc",
      example: `korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.midi.cc(-1, 74, value / 2);
});`,
    },
    {
      call: "korg.midi.noteOn",
      example: `korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.midi.noteOn(9, 36 + index, velocity);
  else korg.midi.noteOff(9, 36 + index);
});`,
    },
    {
      call: "korg.midi.noteOff",
      example: `korg.onEvent("beat", () => {
  korg.midi.noteOn(0, 60, 100);
  korg.after(120, () => { korg.midi.noteOff(0, 60); });
});`,
    },
    {
      call: "korg.midi.program",
      example: `korg.onEvent("patternChange", (index) => { korg.midi.program(0, index % 128); });`,
    },
    {
      call: "korg.midi.hold",
      example: `korg.onEvent("ready", () => { korg.midi.hold(3, 1); });
korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0xB0 && data1 == 1) korg.parts[0].cutoff = data2;
});`,
      note: {
        de: "Ein Typ bleibt gehalten, solange irgendein laufendes Plugin ihn hält. Endet ein Plugin, gibt es seine frei.",
        en: "A type stays held as long as any running plugin holds it. A plugin that ends gives its types back.",
      },
    },
  ],
  audio: [
    {
      call: "korg.audio.level",
      example: `korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
  korg.display.rect(4, 34, 1 + korg.audio.level(1) / 3, 10);
});`,
      note: {
        de: "Welche Seite links ist, ist am Gerät nicht geprüft. Quelle: [Messung](../messungen/2026-11-11-plugin-api31-audio-level.md).",
        en: "Which side is left is not checked on the device. Source: [measurement](../messungen/2026-11-11-plugin-api31-audio-level.md) (German).",
      },
    },
    {
      call: "korg.audio.capture",
      example: `let status = 0;
korg.app("Listen", "TOOLS");
korg.onEvent("open", () => { status = korg.audio.capture(1); });
korg.onEvent("frame", () => { status = korg.audio.capture(1); });
korg.onEvent("close", () => { korg.audio.capture(0); });`,
      note: {
        de: "17 ist das Paar aus Part 1 und 2, 24 das aus Part 15 und 16. 25 ist alles zusammen, so wie RESAMPLING es aufnimmt (ab API Version 42). Auch `korg.audio.spectrum` und `korg.audio.wave` halten die Aufnahme am Laufen.",
        en: "17 is the pair of parts 1 and 2, 24 that of parts 15 and 16. 25 is everything together, as RESAMPLING records it (from API version 42). `korg.audio.spectrum` and `korg.audio.wave` keep the capture running too.",
      },
    },
    {
      call: "korg.audio.spectrum",
      example: `const bands = new Array(32);
korg.app("Spectrum", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 32; i++) korg.display.rect(i * 4, 63 - bands[i] / 2, 3, 1 + bands[i] / 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });`,
      note: {
        de: "Die Bänder sind logarithmisch geteilt, 96 ist ein Sinus mit voller Aussteuerung. Weniger `bins` fassen je das lauteste Band zusammen.",
        en: "The bands are spaced logarithmically, 96 is a sine at full level. Fewer `bins` each take the loudest band.",
      },
    },
    {
      call: "korg.audio.frequency",
      example: `const bands = new Array(32);
const hz = new Array(32);
korg.app("Loudest", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(25); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.audio.frequency(hz, 32, 0);
  let top = 0;
  for (let i = 1; i < 32; i++) if (bands[i] > bands[top]) top = i;
  korg.display.clear();
  korg.display.textNumber("Hz ", hz[top], 4, 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });`,
      note: {
        de: "Nimmt dieselben Bänder wie `korg.audio.spectrum`. Ein einzelner Ton kommt im Emulator auf 1 Hz genau heraus.",
        en: "Takes the same bands as `korg.audio.spectrum`. A single tone comes out to within 1 Hz in the emulator.",
      },
    },
    {
      call: "korg.audio.wave",
      example: `const wave = new Array(128);
korg.app("Scope", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.wave(wave) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 128; i++) korg.display.pixel(i, 32 - wave[i] / 5, 1);
});
korg.onEvent("close", () => { korg.audio.capture(0); });`,
    },
    {
      call: "korg.read.sampleName",
      example: `const name = new Array(16);
korg.app("Sample", "TOOLS");
korg.onEvent("open", () => {
  korg.read.sampleName(name, korg.parts[0].sample);
  korg.display.chars(name, 4, 2, 16);
});`,
      note: {
        de: "`slot` ist die Nummer am Display minus 1, wie der Wert `sample` eines Parts. Quelle: [Messung](../messungen/2026-11-11-plugin-api33-samples.md).",
        en: "`slot` is the number on the display minus 1, like the value `sample` of a part. Source: [measurement](../messungen/2026-11-11-plugin-api33-samples.md) (German).",
      },
    },
    {
      call: "korg.read.sampleInfo",
      example: `korg.app("Rate", "TOOLS");
korg.onEvent("open", () => {
  korg.display.textNumber("Hz ", korg.read.sampleInfo(korg.parts[0].sample, 7), 4, 2);
});`,
      note: {
        de: "Start, Ende und Loop sind die Rohwerte der Sample-Datei, ihre Einheit ist nicht gemessen. Tune geht von -128 bis 127. Ein leerer Slot gibt 0.",
        en: "Start, end and loop are the raw values of the sample file, their unit is not measured. Tune goes from -128 to 127. An empty slot gives 0.",
      },
    },
  ],
  storage: [
    {
      property: "korg.store[]", title: "korg.store[0] = 5",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});`,
    },
    {
      call: "korg.store.get",
      example: `let speed = korg.store.get(0, 4);`,
      note: {
        de: "Nimm es statt `korg.store[0]`, wenn der erste Start einen anderen Wert als 0 braucht.",
        en: "Use it instead of `korg.store[0]` when the first start needs a value other than 0.",
      },
    },
    {
      call: "korg.store.save",
      example: `let speed = korg.store.get(0, 4);
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id != page) return;
  speed = value;
  korg.store[0] = value;
  korg.store.save();
});`,
    },
    {
      call: "korg.file.write",
      example: `const notes = [48, 52, 55, 60];
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.file.write(notes, 0, 0);
});`,
      note: {
        de: "Eine Lücke hinter dem alten Ende liest sich als 0. Geschrieben wird frühestens 2 Sekunden nach dem letzten Schreiben auf die Karte.",
        en: "A gap behind the old end reads as 0. It is written at the earliest 2 seconds after the last write to the card.",
      },
    },
    {
      call: "korg.file.read",
      example: `const notes = new Array(4);
korg.onEvent("ready", () => {
  if (korg.file.read(notes, 0, 0) == 4) korg.led.TAP = 255;
});`,
      note: {
        de: `0 heißt: die Datei gibt es nicht. -1 kommt außerhalb des Hauptbildschirms und des Menüs BLECH, ohne lesbare Karte und solange noch eine Datei auf das Schreiben
wartet. Quelle: [Messung](../messungen/2026-11-17-plugin-daten-heap.md).`,
        en: `0 means the file does not exist. -1 comes outside the main screen and the BLECH menu, without a readable card and while a file is still waiting to be
written. Source: [measurement](../messungen/2026-11-17-plugin-daten-heap.md) (German).`,
      },
    },
    {
      call: "korg.file.count",
      example: `korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  korg.display.number(korg.file.count(0), 4, 2);
});`,
    },
    {
      call: "korg.file.name",
      example: `const name = new Array(18);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.name(name, 0, 0) > 0) korg.display.chars(name, 4, 2, 17);
});`,
      note: {
        de: "Ein längerer Name wird auf 15 Zeichen und \"..\" gekürzt.",
        en: "A longer name is cut to 15 characters and \"..\".",
      },
    },
    {
      call: "korg.file.picture",
      example: `const picture = new Array(1024);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.picture(picture, 0, 0, 0) > 0) korg.display.bitmap(picture, 0, 0, 128);
});`,
      note: {
        de: `Eine \`.bmp\` hat ein Bild, eine \`.blla\` erst die Fortschrittsbilder, dann die Schleife. Mit DISPLAY INVERT kommen alle Bits umgedreht, damit das Bild wie beim Start aussieht
(im Emulator gemessen, [Messung](../messungen/2026-11-16-media-polaritaet.md)).`,
        en: `A \`.bmp\` has one picture, a \`.blla\` first the progress pictures, then the loop. With DISPLAY INVERT every bit comes flipped, so the picture looks as it does at the start
(measured in the emulator, [measurement](../messungen/2026-11-16-media-polaritaet.md), German).`,
      },
    },
    {
      call: "korg.file.frame",
      example: `const picture = new Array(1024);
let index = 0;
korg.app("Gif", "TOOLS");
korg.onEvent("open", () => { index = 0; });
korg.onEvent("frame", () => {
  if (korg.file.frame(picture, 0, index) <= 0) { index = 0; return; }
  korg.display.clear();
  korg.display.bitmap(picture, 0, 0, 128);
  index += 1;
});`,
      note: {
        de: "Die Datei liegt unter `KORG/blechtribe/Gif/`, der [Editor](editor.md) macht sie aus einem GIF. Das Feld braucht 1024 Plätze.",
        en: "The file is under `KORG/blechtribe/Gif/`, the [editor](editor.en.md) makes it from a GIF. The array needs 1024 slots.",
      },
    },
  ],
  settings: [
    {
      call: "korg.menu.add",
      example: `let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});`,
      note: {
        de: "Der Name hat höchstens 15 Zeichen, alle Plugins zusammen haben 12 Seiten. Derselbe Name vom selben Plugin ist dieselbe Seite.",
        en: "The name has at most 15 characters, all plugins together have 12 pages. The same name from the same plugin is the same page.",
      },
    },
    {
      action: "korg.menu.blech.write",
      example: `korg.app("Invert", "TOOLS");
korg.onEvent("open", () => {
  korg.menu.blech.customizations.display.invert = 1 - korg.menu.blech.customizations.display.invert;
  korg.menu.blech.write();
});`,
      note: {
        de: "Geschrieben wird frühestens 2 Sekunden nach dem letzten Mal. Ruf es sparsam, etwa wenn ein Wert dauerhaft bleiben soll.",
        en: "It is written at the earliest 2 seconds after the last time. Call it sparingly, for instance when a value is meant to stay.",
      },
    },
    {
      leaves: ["korg.menu.blech.customizations.display."], title: "korg.menu.blech.customizations.display",
      example: `let light = 15;
korg.app("Dark", "TOOLS");
korg.onEvent("open", () => {
  light = korg.menu.blech.customizations.display.intensity;
  korg.menu.blech.customizations.display.intensity = 0;
});
korg.onEvent("close", () => { korg.menu.blech.customizations.display.intensity = light; });`,
    },
    {
      leaves: ["korg.menu.blech.customizations.led."], title: "korg.menu.blech.customizations.led",
      example: `korg.onEvent("play", () => {
  korg.menu.blech.customizations.led.mode = 1;
  korg.menu.blech.customizations.led.red = 15;
});`,
    },
    {
      leaves: ["korg.menu.blech.customizations.padColor."], title: "korg.menu.blech.customizations.padColor",
      example: `korg.onEvent("rec", () => { korg.menu.blech.customizations.padColor.part = 0; });`,
    },
    {
      leaves: ["korg.menu.blech.customizations.powerSave."], title: "korg.menu.blech.customizations.powerSave",
      example: `korg.onEvent("ready", () => { korg.menu.blech.customizations.powerSave.idleSave = 2; });`,
      note: {
        de: "Jedes Setzen von `idleSave` startet die Zeit bis zum Dimmen und bis zum Ausschalten neu. Setz es also nicht in jedem Takt.",
        en: "Every time `idleSave` is set, the time until dimming and until power-off starts again. So do not set it on every beat.",
      },
    },
    {
      leaves: ["korg.menu.blech.features."], title: "korg.menu.blech.features",
      example: `korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.menu.blech.features.noteAssist = 1 - korg.menu.blech.features.noteAssist;
});`,
    },
    {
      leaves: ["korg.global."], title: "korg.global",
      means: {
        triggerMode: "0 Normal, 1 Seq 1st, 2 Seq Play", velocityCurve: "0 Heavy, 1 Normal, 2 Light, 3 Const96",
        clockMode: "0 Internal, 1 Auto, 2 External USB, 3 External MIDI, 4 External Sync",
        midiChannel: { de: "0 bis 15 für Kanal 1 bis 16", en: "0 to 15 for channel 1 to 16" },
        receiveFilter: "0 Off, 1 Short, 2 Short + Program", sendFilter: "0 Off, 1 Short, 2 Short + Program",
        syncPolarity: "0 Hi, 1 Lo", syncResolution: "0 1 Step, 1 2 Steps", metronome: "0 Off, 1 Rec 0, 2 Rec 1, 3 Rec 2, 4 On", tempoLock: "0 Off, 1 On",
        knobMode: "0 Jump, 1 Catch, 2 Value Scale",
        touchScaleRange: { de: "Oktaven, 0 spielt nur den Grundton", en: "octaves, 0 plays the root note only" },
        lcdContrast: { de: "18 bis 42, das Display zeigt 1 bis 25", en: "18 to 42, the display shows 1 to 25" },
        audioInThru: "0 Off, 1 On", batteryType: { de: "0 Ni-MH, 1 Alkali", en: "0 Ni-MH, 1 alkaline" }, autoPowerOff: "0 Disable, 1 4 hours",
        powerSave: "0 Disable, 1 Auto, 2 Enable", patternChangeLock: "0 Off, 1 On", chainMode: "0 Off, 1 On",
      },
      example: `let before = 0;
korg.app("Metronome", "TOOLS");
korg.onEvent("open", () => {
  before = korg.global.metronome;
  korg.global.metronome = 4;
});
korg.onEvent("close", () => { korg.global.metronome = before; });`,
      note: {
        de: `Setzen ruft dieselbe Funktion wie das Menü, der Wert wirkt sofort. Nur \`clockMode\` lehnt die Firmware wie im Menü ab, solange der Transport in ihrem Zustand 6 bis 9 ist.
Im Emulator gemessen auf Hacktribe, rot und blau, am Gerät nicht ([Messung](../messungen/2026-11-05-plugin-api20-globals.md)).`,
        en: `Setting calls the same function as the menu, the value works at once. Only \`clockMode\` is refused by the firmware, as in the menu, while the transport is in its state 6 to 9.
Measured in the emulator on Hacktribe, red and blue, not on the device ([measurement](../messungen/2026-11-05-plugin-api20-globals.md), German).`,
      },
    },
    {
      leaves: ["korg.system."], title: "korg.system",
      example: `korg.app("Battery", "TOOLS");
korg.onEvent("open", () => {
  if (korg.system.power == 1) korg.display.text("Mains", 4, 2);
  else korg.display.textNumber("Battery ", korg.system.battery, 4, 2);
});`,
      note: {
        de: `\`powerSave\` ist am Netzteil immer 0. Schwach wie das Symbol heißt bei \`battery\` 1. Den [Test-Modus](../test-modus.md) schaltet nur der Rechner über USB, damit kein Plugin das Gerät bei jedem
Start dunkel lassen kann. Messungen: [Stromquelle und Batterie](../messungen/2026-11-11-plugin-api34-system.md), [Energiesparen](../messungen/2026-11-15-plugin-api37-energie.md).`,
        en: `\`powerSave\` is always 0 on mains power. Low, as the symbol shows it, is \`battery\` 1. Only the computer switches the [test mode](../test-modus.md) (German), over USB, so that no plugin can keep the device
dark at every start. Measurements (German): [power source and battery](../messungen/2026-11-11-plugin-api34-system.md), [power saving](../messungen/2026-11-15-plugin-api37-energie.md).`,
      },
    },
    {
      action: "korg.system.keepAwake",
      example: `korg.onEvent("midiIn", (status, data1, data2) => { korg.system.keepAwake(); });`,
      note: {
        de: "Es startet auch die Zeit von IDLE SAVE neu und weckt ein gedimmtes Gerät. Aufrufe wie `korg.pressKey` und `korg.padDown` halten ebenso wach.",
        en: "It also starts the time of IDLE SAVE again and wakes a dimmed device. Calls such as `korg.pressKey` and `korg.padDown` keep it awake as well.",
      },
    },
  ],
});

/**
 * Ways of writing a property replaces, for the page old-calls. A call named here has no entry of its own on the other pages.
 * `use` is the way the documentation shows.
 */
export const OLD_CALLS = Object.freeze([
  ["korg.read.tempo", "korg.tempo"], ["korg.tempo", "korg.tempo = 1280"], ["korg.read.transport", "korg.transport"],
  ["korg.read.pattern", "korg.selectedPattern"], ["korg.pattern", "korg.selectedPattern = 4"],
  ["korg.read.viewedPattern", "korg.viewedPattern"], ["korg.read.nextPattern", "korg.nextPattern"],
  ["korg.read.part", "korg.selectedPart"], ["korg.part", "korg.selectedPart = 3"],
  ["korg.read.step", "korg.parts[i].step"], ["korg.read.mute", "korg.parts[i].muted"], ["korg.mute", "korg.parts[i].muted = 1"],
  ["korg.read.knob", "korg.knobs[i]"], ["korg.led", "korg.leds[i] = 255"], ["korg.store.set", "korg.store[i] = 5"],
  ["korg.read.popups", "korg.display.popups"], ["korg.display.popups", "korg.display.popups = 0"],
]);

/** Calls the compiler writes for paths of the object tree; a plugin does not name them. */
export const INTERNAL_CALLS = Object.freeze(["korg.get", "korg.set"]);
