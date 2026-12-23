import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACCESSORIES } from "../data/accessories.mjs";
import de from "../site/app/i18n-de.mjs";

const GROUPS = ["computer", "audio", "sync", "power", "storage", "other"].map(g => `accessories.group.${g}`);

test("the groups come in the order of the page, each in one block", () => {
  const runs = ACCESSORIES.map(e => e.group).filter((g, i, all) => g !== all[i - 1]);
  assert.deepEqual(runs, GROUPS);
});

test("every entry says what it is good for and what to look out for, with an icon that exists", () => {
  const icons = readFileSync(new URL("../site/app/icons.mjs", import.meta.url), "utf8");
  assert.equal(new Set(ACCESSORIES.map(e => e.id)).size, ACCESSORIES.length);
  for (const e of ACCESSORIES) {
    for (const key of [e.group, e.title, e.text, e.care]) assert.ok(de[key], `${e.id}: ${key}`);
    assert.match(icons, new RegExp(`^  ${e.icon}: \\[`, "m"), `${e.id}: icon ${e.icon}`);
  }
});

test("no entry has a shop link yet: that needs a partner account and Pascal's decision", () => {
  assert.deepEqual(ACCESSORIES.filter(e => e.link !== null).map(e => e.id), []);
});
