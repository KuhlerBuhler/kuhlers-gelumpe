#!/usr/bin/env node
/**
 * Writes the generated parts of the plugin documentation, German and English: the list of pages on the start page (between
 * `<!-- pages -->` and `<!-- /pages -->`) and the entries of each reference page (between `<!-- reference -->` and
 * `<!-- /reference -->`) and the tables of the page names, from the contract, its descriptions, data/plugin-docs/pages.mjs and data/plugin-docs/reference.mjs.
 * `--check` writes nothing and exits 1 when a page differs.
 *
 *   node tools/plugin-reference.mjs [--check]
 */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  API_BY_NAME, EVENTS, EVENT_BY_NAME, EVENT_ARG_SINCE, EVENT_SINCE, DEPRECATED, LIMITS, PART_FIELDS, PART_FIELD_SINCE, PART_WRITES, PART_WRITE_SINCE,
  PATTERN_FIELDS, PATTERN_FIELD_SINCE, PATTERN_WRITES,
} from "../data/script/contract.mjs";
import { API_DOCS, EVENT_DOCS } from "../data/script/describe.mjs";
import { PRESETS } from "../data/script/presets.mjs";
import { DOC_GROUPS, DOC_PAGES, docPath } from "../data/plugin-docs/pages.mjs";
import { KEY_NAMES, LED_NAMES } from "../data/script/names.mjs";
import { OBJECTS } from "../data/script/objects.mjs";
import { KNOB_NAMES, PROPERTY_BY_PATH } from "../data/script/properties.mjs";
import { OLD_CALLS, REFERENCE } from "../data/plugin-docs/reference.mjs";
import { fill, isText } from "../src/text.mjs";
import de from "../site/app/i18n-de.mjs";
import en from "../site/app/i18n-en.mjs";

export const LANGS = Object.freeze(["de", "en"]);
const TABLE = { de, en };
const WORDS = {
  de: {
    groups: { start: "Anfangen", reference: "Nachschlagen", device: "Am Gerät", more: "Mehr" },
    value: "Wert", span: "{min} bis {max}", int: "ganze Zahl", array: "ein globales Feld",
    string: `Text, höchstens ${LIMITS.stringLength} Zeichen`, returns: "Gibt eine ganze Zahl zurück.",
    since: "Ab API {since}.", writeSince: "Setzen ab API {since}.", readOnly: "Nur lesbar.", writeOnly: "Nur setzbar.",
    everywhere: "Überall erlaubt.", events: "In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.",
    notSave: "Überall erlaubt außer in `save`.", only: "Erlaubt nur {list}.", body: "im Rumpf", inEvent: "in `{event}`",
    reading: "Lesen: ", writing: "Setzen: ", and: " und ",
    by: "von {creator}", old: "Alte Schreibweise", today: "Heute", oldCalls: "Durch Eigenschaften ersetzt", deprecated: "Veraltet",
    meaning: "Bedeutung", range: "Bereich", set: "Setzen", api: "Ab API", no: "nein", yes: "ja", readApi: "{since}, setzen {writeSince}",
    name: "Name", number: "Nummer", device: "Gerät", keys: "Tasten", leds: "LEDs", knobs: "Regler",
    padRed: "Pad n, rote LED (n = 1 bis 16)", padBlue: "Pad n, blaue LED, zeigt den gewählten Part (n = 1 bis 16)",
  },
  en: {
    groups: { start: "Getting started", reference: "Look up", device: "On the device", more: "More" },
    value: "Value", span: "{min} to {max}", int: "whole number", array: "a global array",
    string: `text, at most ${LIMITS.stringLength} characters`, returns: "Returns a whole number.",
    since: "From API {since}.", writeSince: "Setting from API {since}.", readOnly: "Read only.", writeOnly: "Set only.",
    everywhere: "Allowed everywhere.", events: "Allowed in every event, not in the body and not in `save`.",
    notSave: "Allowed everywhere except in `save`.", only: "Allowed only {list}.", body: "in the body", inEvent: "in `{event}`",
    reading: "Reading: ", writing: "Setting: ", and: " and ",
    by: "by {creator}", old: "Old way", today: "Today", oldCalls: "Replaced by properties", deprecated: "Deprecated",
    meaning: "Meaning", range: "Range", set: "Setting", api: "From API", no: "no", yes: "yes", readApi: "{since}, setting {writeSince}",
    name: "Name", number: "Number", device: "Device", keys: "Keys", leds: "LEDs", knobs: "Knobs",
    padRed: "Pad n, red LED (n = 1 to 16)", padBlue: "Pad n, blue LED, shows the selected part (n = 1 to 16)",
  },
};

/** A text of the table in `lang`; a text among its values is looked up in the same language. */
function say(value, lang) {
  if (!isText(value)) return String(value);
  const vars = Object.fromEntries(Object.entries(value.vars ?? {}).map(([k, v]) => [k, say(v, lang)]));
  return fill(TABLE[lang][value.key], vars);
}

/** Names of the language in a sentence stand as code. */
const asCode = sentence => sentence.replace(/(?<!`)\bkorg\.[A-Za-z]\w*(?:\.\w+|\[\w+\])*(?:\([^()]*\))?(?: = \w+;?)?/g, "`$&`");

const ALL = EVENTS.map(e => e.name);
const same = (a, b) => a.length === b.length && a.every(n => b.includes(n));

/** Where the calls of an entry are allowed, as one sentence. */
function where(entry, lang) {
  const w = WORDS[lang];
  if (same(entry.events, ALL)) return w.everywhere;
  if (same(entry.events, ALL.filter(n => n !== "start" && n !== "save"))) return w.events;
  if (same(entry.events, ALL.filter(n => n !== "save"))) return w.notSave;
  const names = entry.events.map(n => (n === "start" ? w.body : fill(w.inEvent, { event: n })));
  return fill(w.only, { list: names.length > 1 ? `${names.slice(0, -1).join(", ")}${w.and}${names.at(-1)}` : names[0] });
}

function range(arg, lang) {
  const w = WORDS[lang];
  if (arg.kind === "str") return w.string;
  if (arg.kind === "arr") return w.array;
  return arg.min === -2147483648 && arg.max === 2147483647 ? w.int : fill(w.span, arg);
}

/** The values of an entry, one line each. */
const values = pairs => pairs.map(([name, text]) => `- ${name}: ${text}`).join("\n");
const table = (head, rows) => (rows.length ? [`| ${head.join(" | ")} |`, `|${"---|".repeat(head.length)}`, ...rows.map(r => `| ${r.join(" | ")} |`)].join("\n") : "");

function callParts(name, lang) {
  const w = WORDS[lang], call = API_BY_NAME.get(name);
  return {
    title: `${name}(${call.args.map(a => a.name).join(", ")})`,
    text: say(API_DOCS[name], lang),
    values: values(call.args.map(a => [`\`${a.name}\``, range(a, lang)])),
    facts: [call.returns === "int" ? w.returns : "", where(call, lang), call.since > 1 ? fill(w.since, { since: call.since }) : ""],
  };
}

function propertyParts(path, lang) {
  const w = WORDS[lang], p = PROPERTY_BY_PATH.get(path);
  const read = p.read && API_BY_NAME.get(p.read[0]), write = p.write && API_BY_NAME.get(p.write[0]);
  const arg = (access, call, what) => call?.args[access[1].indexOf(what)];
  const index = arg(p.read ?? p.write, read ?? write, "index"), value = write && arg(p.write, write, "value");
  const since = Math.max(p.since, (read ?? write).since), writeSince = write ? Math.max(p.writeSince, write.since) : 0;
  return {
    title: path.replace("[]", "[i]"),
    text: say(p.text, lang),
    values: values([...(index ? [["`i`", range(index, lang)]] : []), ...(value ? [[w.value, range(value, lang)]] : [])]),
    facts: [
      read && write ? `${w.reading}${lower(where(read, lang))}` : read ? w.readOnly : w.writeOnly,
      read && write ? `${w.writing}${lower(where(write, lang))}` : where(read ?? write, lang),
      since > 1 ? fill(w.since, { since }) : "",
      read && writeSince > since ? fill(w.writeSince, { since: writeSince }) : "",
    ],
  };
}
const lower = s => s[0].toLowerCase() + s.slice(1);

function eventParts(name, lang) {
  const w = WORDS[lang], event = EVENT_BY_NAME.get(name), doc = EVENT_DOCS[name];
  const since = n => (EVENT_ARG_SINCE[name]?.[n] ? ` ${fill(w.since, { since: EVENT_ARG_SINCE[name][n] })}` : "");
  return {
    title: name,
    text: say(doc.text, lang),
    values: values(event.args.map(a => [`\`${a}\``, asCode(say(doc.args[a], lang)) + since(a)])),
    facts: [EVENT_SINCE[name] ? fill(w.since, { since: EVENT_SINCE[name] }) : ""],
  };
}

/** An action of the object tree, `korg.system.keepAwake()`. */
function actionParts(path, lang) {
  const w = WORDS[lang], leaf = OBJECTS.find(o => o.action && o.path === path);
  return { title: `${path}()`, text: say(leaf.text, lang), values: "", facts: [where(API_BY_NAME.get("korg.set"), lang), fill(w.since, { since: leaf.since })] };
}

const FIELDS = {
  pattern: { fields: PATTERN_FIELDS, since: PATTERN_FIELD_SINCE, range: name => PATTERN_WRITES[name]?.slice(-2), call: "korg.seq.setPatternValue", writeSince: {} },
  part: { fields: PART_FIELDS, since: PART_FIELD_SINCE, range: name => PART_WRITES[name]?.slice(-2), call: "korg.seq.setPartValue", writeSince: PART_WRITE_SINCE },
};

/** The values of a pattern or of a part, one row each. */
function fieldsText(kind, lang) {
  const w = WORDS[lang], { fields, since, range: writable, call, writeSince } = FIELDS[kind];
  return table([w.name, w.number, w.meaning, w.set, w.api], fields.map(({ name, text }, i) => {
    const span = writable(name), read = since[name] ?? API_BY_NAME.get("korg.read.patternValue").since;
    const write = Math.max(read, writeSince[name] ?? 0, API_BY_NAME.get(call).since);
    return [`\`${name}\``, i, say(text, lang), span ? fill(w.span, { min: span[0], max: span[1] }) : w.no, span && write > read ? fill(w.readApi, { since: read, writeSince: write }) : read];
  }));
}

/** The settings and states of the object tree below one of the prefixes, one row each. */
function leavesText({ leaves, means }, lang) {
  const w = WORDS[lang], named = o => means[o.path.split(".").at(-1)];
  const meaning = o => (means ? `${o.page}: ${named(o)[lang] ?? named(o)}` : asCode(say(o.text, lang)));
  return table([w.name, w.meaning, w.range, w.set, w.api], leavesBelow(leaves).map(o => [`\`${o.path}\``, meaning(o), fill(w.span, o), o.write ? w.yes : w.no, o.since]));
}
export const leavesBelow = prefixes => OBJECTS.filter(o => !o.action && prefixes.some(prefix => o.path.startsWith(prefix)));

const tableParts = (entry, lang) => ({
  title: entry.title, text: "", facts: [], values: entry.fields ? fieldsText(entry.fields, lang) : leavesText(entry, lang),
});

/** One entry as Markdown: heading, sentence, example, values, facts, note. */
export function entryText(entry, lang) {
  const parts = entry.call ? callParts(entry.call, lang) : entry.event ? eventParts(entry.event, lang) : entry.action ? actionParts(entry.action, lang)
    : entry.property ? propertyParts(entry.property, lang) : tableParts(entry, lang);
  return [
    `### \`${entry.title ?? parts.title}\``,
    asCode(parts.text),
    `\`\`\`js\n${entry.example}\n\`\`\``,
    parts.values,
    parts.facts.filter(Boolean).join(" "),
    entry.note?.[lang] ?? "",
  ].filter(Boolean).join("\n\n");
}

/** The list of pages for the start page. */
export function pagesText(lang) {
  return DOC_GROUPS.map(g => {
    const rows = DOC_PAGES.filter(p => p.group === g && p.id !== "start").map(p => `- [${p.title[lang]}](${docPath(p.id, lang)}): ${p.text[lang]}`);
    return `**${WORDS[lang].groups[g]}**\n\n${rows.join("\n")}`;
  }).join("\n\n");
}

/** The tables of the names for the page `names`; the 32 LEDs of the pads are two rows. */
export function namesText(lang) {
  const w = WORDS[lang], rows = (kind, list) => list.map(n => [`\`korg.${kind}.${n.name}\``, n.value, say(n.label, lang)]);
  const pad = (color, first, label) => [`\`korg.led.PAD_n_${color}\``, `${first} + 2 (n - 1)`, label];
  const block = (title, list) => `**${title}**\n\n${table([w.name, w.number, w.device], list)}`;
  const led = name => LED_NAMES.find(n => n.name === name).value;
  return [
    block(w.keys, rows("key", KEY_NAMES)),
    block(w.leds, [...rows("led", LED_NAMES.filter(n => n.group !== "pad")), pad("RED", led("PAD_1_RED"), w.padRed), pad("BLUE", led("PAD_1_BLUE"), w.padBlue)]),
    block(w.knobs, rows("knobs", KNOB_NAMES)),
  ].join("\n\n");
}

/** The tables of the page old-calls: what a property replaces, and what the contract calls deprecated. */
export function oldCallsText(lang) {
  const w = WORDS[lang], signature = name => `${name}(${API_BY_NAME.get(name).args.map(a => a.name).join(", ")})`;
  const old = OLD_CALLS.map(([name, use]) => [`\`${signature(name)}\``, `\`${use}\``]);
  return [`**${w.oldCalls}**`, table([w.old, w.today], old), `**${w.deprecated}**`,
    table([w.old, w.today, w.api], Object.entries(DEPRECATED).map(([name, d]) => [`\`${name}${name.endsWith(".") ? "*" : ""}\``, `\`${d.use}${name.endsWith(".") ? "*" : ""}\``, d.since]))].join("\n\n");
}

/** The plugins of the catalog by category, with the texts the app shows. */
export function catalogText(lang) {
  const w = WORDS[lang], keys = [...new Set(PRESETS.map(p => p.category.key))];
  const own = "Kuhler Buhler", creators = p => p.creator.replace(new RegExp(`(, )?${own}$`), "");
  const item = p => `**${p.title}**${creators(p) ? ` (${fill(w.by, { creator: creators(p) })})` : ""}: ${say(p.description, lang)}${(p.controls ?? []).map(c => `\n  - ${say(c, lang)}`).join("")}`;
  return keys.map(key => `### ${say({ key }, lang)}\n\n${PRESETS.filter(p => p.category.key === key).map(p => `- ${item(p)}`).join("\n")}`).join("\n\n");
}

const between = (doc, name, body, path) => {
  const start = `<!-- ${name} -->`, end = `<!-- /${name} -->`;
  const a = doc.indexOf(start), b = doc.indexOf(end);
  if (a < 0 || b < a) throw new Error(`${path}: no ${start} ... ${end}`);
  return `${doc.slice(0, a + start.length)}\n\n${body}\n\n${doc.slice(b)}`;
};

/** The page with its generated part as it is now. */
export function withReference(doc, id, lang) {
  const path = docPath(id, lang);
  if (id === "start") return between(doc, "pages", pagesText(lang), path);
  if (id === "names") return between(doc, "names", namesText(lang), path);
  if (id === "examples") return between(doc, "catalog", catalogText(lang), path);
  if (id === "old-calls") return between(doc, "reference", oldCallsText(lang), path);
  return REFERENCE[id] ? between(doc, "reference", REFERENCE[id].map(e => entryText(e, lang)).join("\n\n"), path) : doc;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const check = process.argv.includes("--check");
  let stale = false;
  for (const { id } of DOC_PAGES) for (const lang of LANGS) {
    const path = `docs/${docPath(id, lang)}`, file = fileURLToPath(new URL(`../${path}`, import.meta.url));
    if (!existsSync(file)) { console.error(`${path}: missing`); stale = true; continue; }
    const doc = readFileSync(file, "utf8"), next = withReference(doc, id, lang);
    if (doc === next) continue;
    stale = true;
    if (check) console.error(`${path}: not current, run node tools/plugin-reference.mjs`);
    else { writeFileSync(file, next); console.log(`wrote ${path}`); }
  }
  process.exit(check && stale ? 1 : 0);
}
