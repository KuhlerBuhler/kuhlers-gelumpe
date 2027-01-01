/**
 * The design system page, served only by the local server (DEV_ROUTES in tools/serve.mjs). Nothing here copies the app:
 * tokens are read from the loaded CSS, the live examples call the app's own modules, and the markup under an example is
 * the example's source. Added to it: `<i data-icon="x">` in index.html stands for icon("x").
 */
import { el, control } from "/app/fields.mjs";
import { icon, ICON_NAMES } from "/app/icons.mjs";
import { stateText } from "/app/state.mjs";
import { toast } from "/app/toast.mjs";
import { choiceGroup, choiceCard, markChoices } from "/app/patcher-cards.mjs";
import { chipPick } from "/app/chip-pick.mjs";
import { growing, iconButton, twoClickDelete } from "/app/controls.mjs";
import { dropzoneClear } from "/app/dropzone-clear.mjs";
import { catalogBrowse } from "/app/catalog-browse.mjs";
import { knob } from "/app/fx-knob.mjs";
import { soundPlayer } from "/app/playback.mjs";
import { drawDisplay, drawCharacters, textScreen, ESX_LCD } from "/app/emulator.mjs";
import { devicePanel } from "/app/panel.mjs";
import { esxPanel } from "/app/panel-esx.mjs";
import { e2Outline, e2Keys } from "/app/e2-art.mjs";
import { esxOutline } from "/app/esx-art.mjs";
import { parseMarkdown } from "/app/markdown.mjs";
import { toWav16 } from "/src/loop-cut.mjs";
import { field } from "/src/map/index.mjs";
import { PADS } from "/data/panel.mjs";

const $ = selector => document.querySelector(selector);
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();

// ---------------------------------------------------------------- tokens

const COLOR_GROUPS = [
  ["Flächen", ["--color-bg-page", "--color-bg-page-alt", "--color-bg-page-deep", "--color-bg-popover", "--color-surface-panel", "--color-surface-panel-alt", "--color-surface-item-muted", "--color-surface-item-strong"]],
  ["Text", ["--color-text-primary", "--color-text-secondary", "--color-text-muted", "--color-text-accent", "--color-text-warning", "--color-text-danger"]],
  ["Rand", ["--color-border-strong", "--color-border-muted", "--color-border-dashed", "--color-border-accent-strong", "--color-focus-ring"]],
  ["Akzent", ["--color-accent-primary", "--color-accent-primary-contrast", "--color-accent-primary-ring", "--color-accent-primary-ring-soft"]],
  ["Status", ["--color-status-ok", "--color-status-warn", "--color-status-error"]],
  ["Gerät: rot, blau, Display hell und dunkel", ["--color-status-error", "--color-chart-blue", "--color-print-paper", "--color-print-ink"]],
];

const TYPE = [
  ["--text-display", "Moin, Kuhler.", "--font-display", 700],
  ["--text-4xl", "Seitentitel", "--font-display", 700],
  ["--text-3xl", "Seitentitel mobil", "--font-display", 700],
  ["--text-2xl", "Abschnitt", "--font-display", 700],
  ["--text-xl", "Kartentitel", "--font-display", 600],
  ["--text-lg", "Einleitung, Titel in der Navbar", "--font-sans", 400],
  ["--text-base", "Fließtext", "--font-sans", 400],
  ["--text-md", "Text in Karten und Listen", "--font-sans", 400],
  ["--text-sm", "Buttons, Eingaben, Tabellen", "--font-sans", 500],
  ["--text-xs", "1,2 s · Mono · 48 kHz", "--font-mono", 500],
  ["--text-2xs", "LABEL", "--font-mono", 500],
];

const named = (name, value) => [el("span", { className: "ds-swatch-name", textContent: name }), el("span", { className: "ds-swatch-value", textContent: value || "nicht definiert" })];

function swatch(name) {
  const fill = el("span");
  fill.style.background = `var(${name})`;
  return el("div", { className: "ds-swatch" }, [el("span", { className: "ds-chip" }, fill), el("span", { className: "ds-swatch-text" }, named(name, token(name)))]);
}

function renderTokens() {
  $("#dsSwatches").append(...COLOR_GROUPS.map(([title, names]) => el("div", { className: "ds-stack" }, [
    el("h3", { className: "ds-h3", textContent: title }), el("div", { className: "ds-swatches" }, names.map(swatch)),
  ])));
  $("#dsTypeScale").append(...TYPE.map(([name, text, family, weight]) => {
    const sample = el("span", { className: "ds-type-sample", textContent: text });
    Object.assign(sample.style, { fontSize: `var(${name})`, fontFamily: `var(${family})`, fontWeight: weight });
    return el("div", { className: "ds-type-row" }, [el("span", { className: "ui-section-meta", textContent: `${name} · ${token(name)}` }), sample]);
  }));
  $("#dsSpace").append(...[1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16].map(n => {
    const bar = el("span", { className: "ds-space-bar" });
    bar.style.width = `var(--space-${n})`;
    return el("div", { className: "ds-space-row" }, [el("span", { className: "ui-section-meta", textContent: `--space-${n} · ${token(`--space-${n}`)}` }), bar]);
  }));
  $("#dsRadius").append(...["xs", "sm", "md", "lg", "xl", "2xl", "pill"].map(n => {
    const box = el("span", { className: "ds-radius-box" });
    box.style.borderRadius = `var(--radius-${n})`;
    return el("div", { className: "ds-radius-item" }, [box, el("span", { className: "ui-section-meta", textContent: `${n} · ${token(`--radius-${n}`)}` })]);
  }));
  $("#dsMotion").append(...["--dur-fast", "--dur-base", "--dur-slow", "--ease-out"].map(name => el("div", { className: "ds-token-row" }, named(name, token(name)))));
}

// ---------------------------------------------------------------- live examples

/** The display is drawn once its canvas is in the page, where it has its colours. */
const afterMount = [];
const picture = (lines, cls = "ui-card-media") => {
  const canvas = el("canvas", { className: `cee-lcd cee-catalog-thumb ${cls}`, width: 128, height: 64 });
  canvas.setAttribute("aria-hidden", "true");
  afterMount.push(() => drawDisplay(canvas, textScreen(lines)));
  return canvas;
};
const button = (label, onclick, cls = "btn") => el("button", { type: "button", className: cls, textContent: label, onclick });
/** Two lines of the ESX-1's display: 8 and 6 characters, then its 64 bytes of own characters. */
const esxScreen = (first, second) => new Uint8Array([...new TextEncoder().encode(first.padEnd(8) + second.padEnd(6)), ...new Uint8Array(64)]);

/** Each example by its data-demo: what it returns goes into the page, its source stands below. */
const DEMOS = {
  mediaCards() {
    const outline = e2Outline("Rote Electribe");
    const device = el("li", { className: "ui-card ui-card--media" }, [outline, el("span", { className: "ui-card-body" }, [el("h3", {}, "Rote Electribe"), el("p", {}, "Umriss links, Text rechts")])]);
    device.dataset.media = "side";
    device.dataset.device = "red";
    return el("ul", { className: "ui-card-grid" }, [
      el("li", { className: "ui-card ui-card--media" }, [picture(["ROM", "INFO"]), el("h3", {}, "Mit Display"), el("p", {}, "Bild über die ganze Breite")]),
      device,
    ]);
  },
  player() {
    const rate = 44100;
    const sound = Float32Array.from({ length: rate * 2 }, (_, i) => Math.sin((i / rate) * 2 * Math.PI * 110) * Math.exp(-((i / rate) % 0.5) * 8) * 0.8);
    const player = more => soundPlayer({ name: "Beispiel", seconds: 2, load: async () => toWav16(sound, rate), onError: error => toast(error.message, "error"), ...more }).node;
    const list = el("ul", { className: "ui-card-grid" }, el("li", { className: "ui-card ui-card--static cee-sound" }, player({ title: "Beispiel als Karte", meta: "2 s · Mono", actions: [iconButton("", "download", "Speichern")] })));
    return el("div", { className: "cee-sec" }, [player(), list]);
  },
  growing() {
    const names = Array.from({ length: 40 }, (_, i) => `Eintrag ${i + 1}`);
    const list = el("ul", { className: "ui-list ui-list-plain" });
    const render = () => list.replaceChildren(...more.cut(names).map(name => el("li", { className: "ui-row" }, el("span", { className: "ui-row-text" }, el("span", { className: "ui-row-title", textContent: name })))));
    const more = growing(list, render);
    render();
    return list;
  },
  twoClickDelete() {
    return twoClickDelete("Sound löschen", "Sound wirklich löschen", () => toast("Gelöscht", "ok"));
  },
  choiceCards() {
    const group = choiceGroup("ds-choice", "Gerät");
    const pick = value => markChoices(group, value);
    const text = (name, sub) => el("span", { className: "ui-card-body" }, [el("strong", { className: "ui-card-title", textContent: name }), el("span", { textContent: sub })]);
    group.append(
      choiceCard("ds-choice-red", "red", [e2Outline("Rote Electribe"), text("Rot", "Sampler")], pick, { device: "red" }),
      choiceCard("ds-choice-blue", "blue", [e2Outline("Blaue Electribe"), text("Blau", "Synth")], pick, { device: "blue" }),
      choiceCard("ds-choice-esx", "esx", [esxOutline("ESX-1"), text("ESX-1", "Gerade nicht wählbar")], pick, { device: "esx", locked: true }),
    );
    pick("red");
    return group;
  },
  checkList() {
    return el("ul", { className: "ui-list" }, [
      ["ok", "OK", "Die Firmware startet."], ["warn", "Hinweis", "Dieser Effekt wurde noch nie am Gerät gehört."], ["error", "Fehler", "Die Datei ist zu kurz."],
    ].map(([tone, word, text]) => el("li", { className: "ui-row" }, [stateText(tone, word), el("span", { className: "ui-break", textContent: text })])));
  },
  states() {
    return [["ok", "Fertig"], ["running", "Läuft"], ["warn", "Achtung"], ["error", "Fehler"], ["info", "Info"]].map(([tone, word]) => stateText(tone, word));
  },
  chipPick() {
    const options = [["hard", "hart", "soft"], ["soft", "weich", "hard"], ["dark", "dunkel"], ["warm", "warm"]].map(([value, text, not]) => ({ value, text, not }));
    const { title, group } = chipPick("ds-chip-pick", el("span", { className: "ui-field-label", textContent: "Klang" }), { options });
    return el("div", { className: "ui-field" }, [title, group]);
  },
  toasts() {
    return [
      button("Erfolg", () => toast("Gespeichert.", "ok")),
      button("Info", () => toast("Die Electribe ist verbunden.")),
      button("Fehler", () => toast("Die Electribe antwortet nicht.", "error"), "btn danger"),
      button("Mit Aktion", () => toast("Plugin gelöscht.", "info", { stay: true, action: { label: "Zurückholen", run: () => toast("Wieder da.", "ok") } })),
    ];
  },
  catalog() {
    const items = [["Snake", "game", "Spiele"], ["Pong", "game", "Spiele"], ["Euklid", "seq", "Sequencer"], ["Würfel", "seq", "Sequencer"], ["Uhr", "view", "Anzeige"]]
      .map(([name, key, label]) => ({ name, category: { key, label } }));
    return catalogBrowse({
      id: "ds-catalog",
      items,
      categoryOf: item => item.category,
      textOf: item => [item.name],
      card: item => el("li", { className: "ui-card" }, [el("h3", {}, el("button", { type: "button", className: "ui-card-link", textContent: item.name })), el("p", { textContent: item.category.label })]),
      words: { searchLabel: "Beispiele durchsuchen", all: "Alle", none: "Nichts gefunden." },
    });
  },
  knobs() {
    return [
      knob("ds-knob-a", "Drive", null, 0, 127, 80, () => {}).node,
      knob("ds-knob-b", "Stärke", null, -63, 63, -20, () => {}).node,
      knob("ds-knob-c", "Nur lesen", null, 0, 127, 40, () => {}, { readOnly: true }).node,
    ];
  },
  controls() {
    const values = { "pattern.name": "Hardtekk 01", "pattern.tempo": 1700, "pattern.swing": 0, "pattern.beat": 0, "pattern.scale": 0, "part.mute": 0 };
    return Object.keys(values).map(id => control(field(id), () => values[id], raw => { values[id] = raw; }).node);
  },
  displays() {
    const light = el("canvas", { className: "cee-lcd ds-display", width: 128, height: 64 });
    light.setAttribute("role", "img");
    light.setAttribute("aria-label", "Display: NO FIRMWARE");
    afterMount.push(() => drawDisplay(light, textScreen(["NO", "FIRMWARE"])));
    return [light, picture(["NO", "FIRMWARE"], "ds-display")];
  },
  outlines() {
    const figure = (device, drawing, caption) => {
      const node = el("figure", { className: "ds-device" }, [drawing, el("figcaption", { className: "ui-section-meta", textContent: caption })]);
      node.dataset.device = device;
      return node;
    };
    return [
      figure("red", e2Outline("Rote Electribe"), "e2Outline, red"),
      figure("blue", e2Outline("Blaue Electribe"), "e2Outline, blue"),
      figure("esx", esxOutline("ESX-1"), "esxOutline"),
      figure("grey", e2Keys("SHIFT halten, MENU drücken", { press: ["menu"], near: ["shift"] }), "e2Keys: MENU drücken, SHIFT halten"),
    ];
  },
  panelE2() {
    const lcd = el("canvas", { className: "cee-lcd", width: 128, height: 64 });
    const panel = devicePanel(() => {}, { prefix: "ds-e2" });
    afterMount.push(() => {
      panel.setPower(true);
      panel.showLeds(Object.fromEntries(PADS.flatMap((p, i) => [[p.ledRed, i % 4 ? 0 : 255], [p.ledBlue, i % 3 ? 0 : 255]])));
      drawDisplay(lcd, textScreen(["NO", "FIRMWARE"]));
    });
    return panel.build(lcd);
  },
  panelEsx() {
    const lcd = el("canvas", { className: "cee-lcd cee-esx-lcd", width: ESX_LCD.width, height: ESX_LCD.height });
    const panel = esxPanel(() => {}, { prefix: "ds-esx" });
    afterMount.push(() => { panel.setPower(true); drawCharacters(lcd, esxScreen("GELUMPE", "120.0")); });
    return panel.build(lcd);
  },
  docs() {
    const source = [
      "### Plugin starten", "Drück SHIFT und EXIT, dann `korg.print(\"Moin\")`.",
      "- Erster Punkt", "- Zweiter Punkt", "",
      "> Ein Hinweis aus der Doku.", "",
      "| Aufruf | Macht |", "|---|---|", "| `korg.print` | schreibt aufs Display |", "",
      "```js", "korg.print(\"Moin\");", "```",
    ].join("\n");
    return el("div", { className: "cee-doc-section" }, parseMarkdown(source, { onCopy: code => navigator.clipboard.writeText(code) }).blocks.map(b => b.node));
  },
};

// ---------------------------------------------------------------- source below each example

/** `text` without the indentation all its lines share. */
function dedent(text) {
  const lines = text.replace(/^\n+|\s+$/g, "").split("\n");
  const indent = Math.min(...lines.filter(l => l.trim()).map(l => l.match(/^ */)[0].length));
  return lines.map(l => l.slice(indent)).join("\n");
}

function sourceBelow(demo, label, text) {
  demo.after(el("details", { className: "ds-code" }, [el("summary", { textContent: label }), el("pre", { tabIndex: 0 }, el("code", { textContent: text }))]));
}

function renderDemos() {
  for (const demo of document.querySelectorAll(".ds-demo[data-code]")) {
    sourceBelow(demo, "Markup", dedent(demo.innerHTML).replace(/<i data-icon="(\w+)"><\/i>/g, "{icon(\"$1\")}"));
  }
  for (const node of document.querySelectorAll("i[data-icon]")) node.replaceWith(icon(node.dataset.icon));
  for (const demo of document.querySelectorAll("[data-demo]")) {
    const build = DEMOS[demo.dataset.demo];
    demo.append(...[build()].flat());
    // The body of the method alone: its first line names it, its last closes it.
    sourceBelow(demo, "Code", dedent(build.toString().split("\n").slice(1, -1).join("\n")));
  }
  for (const draw of afterMount) draw();
  $("#dsIcons").append(...ICON_NAMES.map(name => el("li", {}, [icon(name), el("span", { textContent: name })])));
}

// ---------------------------------------------------------------- behaviour of the static examples

function wire() {
  const ui = window.ui;
  $("#dsFieldErr").addEventListener("click", () => ui.setFieldError("dsName", "Bitte einen Namen eingeben."));
  $("#dsFieldOk").addEventListener("click", () => ui.setFieldError("dsName", null));
  const show = value => { $("#dsDialogResult").textContent = `Ergebnis: ${JSON.stringify(value)}`; };
  $("#dsConfirm").addEventListener("click", async () => show(await ui.confirm({ title: "Pattern überschreiben?", text: "Auf Platz 12 liegt schon eins.", confirmLabel: "Überschreiben" })));
  $("#dsConfirmDanger").addEventListener("click", async () => show(await ui.confirm({ title: "Plugin löschen?", text: "Das lässt sich nicht rückgängig machen.", danger: true })));
  $("#dsPrompt").addEventListener("click", async () => show(await ui.prompt({ title: "Neuer Name", label: "Name", value: "Hardtekk 01" })));
  ui.tabs($("#dsTabs"));
  dropzoneClear($("#dsDrop"));
  for (const range of document.querySelectorAll(".ui-range")) ui.syncRange(range);
}

/** Marks the section on screen in the list on the left and keeps it in view there. */
function followScroll() {
  const links = new Map([...document.querySelectorAll(".ds-nav a")].map(a => [a.hash.slice(1), a]));
  const observer = new IntersectionObserver(entries => {
    const seen = entries.find(e => e.isIntersecting)?.target.id;
    if (!seen) return;
    for (const [id, a] of links) if (id === seen) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
    // The list alone scrolls to it: scrollIntoView would move the page as well.
    const side = $("#dsNav");
    const [box, link] = [side, links.get(seen)].map(n => n.getBoundingClientRect());
    if (link.top < box.top || link.bottom > box.bottom) side.scrollTop += link.top - box.top - box.height / 2;
  }, { rootMargin: "-20% 0px -75%" });
  for (const id of links.keys()) observer.observe(document.getElementById(id));
}

renderTokens();
renderDemos();
wire();
followScroll();
// The examples above push the target of a link like #katalog down after the browser went there.
if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
