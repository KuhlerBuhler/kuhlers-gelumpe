import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { API, DEPRECATED, EVENTS, INTERNAL_EVENTS } from "../data/script/contract.mjs";
import { OBJECTS } from "../data/script/objects.mjs";
import { PROPERTIES } from "../data/script/properties.mjs";
import { DOC_PAGES, docPath } from "../data/plugin-docs/pages.mjs";
import { INTERNAL_CALLS, OLD_CALLS, REFERENCE } from "../data/plugin-docs/reference.mjs";
import { compile, formatError } from "../src/script/compiler.mjs";
import { SimDevice } from "../src/script/sim.mjs";
import { KEY_NAMES } from "../data/script/names.mjs";
import { leavesBelow, withReference } from "../tools/plugin-reference.mjs";

const LANGS = ["de", "en"];
const read = path => readFileSync(new URL(`../docs/${path}`, import.meta.url), "utf8");
const examples = text => [...text.matchAll(/```js\n([\s\S]*?)```/g)].map(m => m[1]);
const entries = Object.values(REFERENCE).flat();
const documented = kind => new Set(entries.map(e => e[kind]).filter(Boolean));

test("every call, event, property and setting has an entry with an example", () => {
  const old = new Set([...OLD_CALLS.map(([name]) => name), ...INTERNAL_CALLS, ...Object.keys(DEPRECATED)]);
  const leaves = new Set(entries.flatMap(e => (e.leaves ? leavesBelow(e.leaves).map(o => o.path) : [])));
  const calls = documented("call"), events = documented("event"), properties = documented("property"), actions = documented("action");
  assert.deepEqual(API.map(a => a.name).filter(n => !calls.has(n) && !old.has(n)), [], "calls");
  assert.deepEqual(EVENTS.map(e => e.name).filter(n => n !== "start" && !events.has(n) && !INTERNAL_EVENTS.includes(n)), [], "events");
  assert.deepEqual(OBJECTS.filter(o => (o.action ? !actions.has(o.path) : !leaves.has(o.path) && !properties.has(o.path))).map(o => o.path), [], "settings");
  // The fields of a pattern and of a part stand in tables, one row each.
  const isField = path => /^korg\.(current|pattern\.current|patterns\[\]|parts\[\])\./.test(path);
  assert.deepEqual(PROPERTIES.map(p => p.path).filter(p => !old.has(p) && !properties.has(p) && !leaves.has(p) && !isField(p)), [], "properties");
  assert.deepEqual(entries.filter(e => !e.example).map(e => e.call ?? e.event ?? e.property ?? e.action ?? e.title), [], "examples");
});

test("the generated parts of the pages are up to date", () => {
  for (const { id } of DOC_PAGES) for (const lang of LANGS) {
    const path = docPath(id, lang), text = read(path);
    assert.equal(text, withReference(text, id, lang), `docs/${path}: run node tools/plugin-reference.mjs`);
  }
});

test("docs/plugins/ holds exactly the listed pages, each under its title", () => {
  const listed = DOC_PAGES.filter(p => p.id !== "start").flatMap(p => LANGS.map(lang => docPath(p.id, lang).slice("plugins/".length)));
  assert.deepEqual(readdirSync(new URL("../docs/plugins/", import.meta.url)).filter(n => n.endsWith(".md")).sort(), listed.sort());
  for (const { id, title } of DOC_PAGES) for (const lang of LANGS) assert.ok(read(docPath(id, lang)).startsWith(`# ${title[lang]}\n`), docPath(id, lang));
});

test("links between the plugin pages lead to a heading that exists", () => {
  const slug = text => text.replace(/[`*]/g, "").trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
  const anchors = text => new Set([...[...text.matchAll(/^#+ (.+)$/gm)].map(m => slug(m[1])), ...[...text.matchAll(/<a id="([^"]+)"/g)].map(m => m[1])]);
  const dead = [];
  for (const path of [...DOC_PAGES.flatMap(p => LANGS.map(lang => docPath(p.id, lang))), "plugins.fr.md"]) {
    for (const [, target] of read(path).matchAll(/\]\(([^)\s]*#[^)\s]+)\)/g)) {
      if (/^https?:/.test(target)) continue;
      const url = new URL(target, `http://docs/${path}`), file = decodeURIComponent(url.pathname.slice(1));
      if (!existsSync(new URL(`../docs/${file}`, import.meta.url)) || !anchors(read(file)).has(decodeURIComponent(url.hash.slice(1)))) dead.push(`${path}: ${target}`);
    }
  }
  assert.deepEqual(dead, []);
});

/** What a player does to the device, each as an event with values from both ends of its range. */
const INPUTS = [
  ["play"], ["rec"], ["step", 0], ["step", 63], ["beat"], ["knob", 0, 255], ["knob", 3, 0], ["encoder", 2, -3], ["pad", 0, 1, 127], ["pad", 15, 0, 0],
  ["touch", 0, 0, 1], ["touch", 1023, 1023, 0], ["mute", 0, 1], ["tempo", 3000], ["touchpadMode", 4], ["padMode", 9], ["screen", 19], ["screen", 1],
  ["write", 249], ["midiIn", 0x90, 60, 127], ["idle", 4], ["idle", 0], ["menu", 0, 16], ["patternChange", 249], ["partChange", 15], ["stop"], ["save"],
  ...KEY_NAMES.filter(k => k.name !== "EXIT").flatMap(k => [["buttonPress", k.value], ["buttonRelease", k.value]]),
];

/** The faults of an example that is loaded, opened when it is an app, and played with every input. */
function play(source) {
  const result = compile(source, { name: "beispiel" });
  if (!result.ok) return result.errors.map(formatError);
  const device = new SimDevice(), faults = [];
  const loaded = device.load(result.blob);
  if (loaded.error) return [loaded.error];
  faults.push(...device.run(3));
  if (source.includes("korg.app(")) device.openApp(0);
  for (const input of INPUTS) { device.post(...input); faults.push(...device.run(1)); }
  return [...faults, ...device.run(30)];
}

test("every example on the plugin pages compiles and runs without an error", () => {
  assert.equal(play("let a = 0;\nkorg.onEvent(\"beat\", () => { korg.led.TAP = 5 / a; });").length, 1, "a division by zero is seen");
  for (const path of [...DOC_PAGES.flatMap(p => LANGS.map(lang => docPath(p.id, lang))), "plugins.fr.md"]) {
    for (const source of examples(read(path))) assert.deepEqual(play(source), [], `docs/${path}\n${source}`);
  }
});
