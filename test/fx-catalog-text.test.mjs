import { test } from "node:test";
import assert from "node:assert/strict";
import { LANGUAGES, loadLanguage, setLanguage, localize } from "../site/app/i18n.mjs";
import { BLOCKS } from "../src/map/index.mjs";
import { FX_CATALOG, MOD_CATALOG } from "../data/fx/catalog.mjs";
import { UNITS, PARAMS } from "../data/fx/labels.mjs";
import { GROUPS } from "../data/map/fx-labels.mjs";

const OTHERS = LANGUAGES.map(([id]) => id).filter(id => id !== "de");
const tableOf = async id => (await import(`../site/app/i18n-${id}-device.mjs`)).default;
// Names of effects, the same in every language.
const NAMES = new Set(["Punch", "Exciter", "Lo-Fi (Decimator)", "Acid Drive", "Chorus", "Flanger", "Phaser", "Tremolo", "Wah", "Mod Delay", "Grain Shifter", "Looper", "Vinyl Break", "Drive", "EQ", "Modulation"]);

test("every description of the effect catalog is translated in every language", async () => {
  try {
    for (const id of OTHERS) {
      await loadLanguage(id);
      const german = [...FX_CATALOG, ...MOD_CATALOG].filter(p => localize(p.description) === p.description).map(p => p.name);
      assert.deepEqual(german, [], id);
    }
  } finally { setLanguage("de"); }
});

test("every block, parameter, group and control row of an effect's page is translated in every language", async () => {
  const { sources, chains } = BLOCKS.get("fxRecord").meta;
  const labels = new Set([
    ...Object.values(UNITS).flatMap(units => Object.values(units).map(([name]) => name)),
    ...Object.values(PARAMS),
    ...GROUPS.map(g => g.label),
    ...sources.flatMap(s => [...Object.values(s.who), ...Object.values(s.states ?? {}).flat()]),
    ...chains.filter(c => !c.stage).map(c => c.label),
  ]);
  for (const id of OTHERS) {
    const table = await tableOf(id);
    assert.deepEqual([...labels].filter(s => !NAMES.has(s) && !Object.hasOwn(table, s)), [], id);
  }
});

test("the translations keep the numbers of the German text and are not empty", async () => {
  const numbers = s => (s.match(/\d+/g) ?? []).sort().join(" ");
  for (const id of OTHERS) {
    const table = await tableOf(id);
    for (const { name, description } of [...FX_CATALOG, ...MOD_CATALOG]) {
      assert.ok(table[description]?.trim(), `${id}: ${name}`);
      assert.equal(numbers(table[description]), numbers(description), `${id}: ${name}`);
    }
  }
});
