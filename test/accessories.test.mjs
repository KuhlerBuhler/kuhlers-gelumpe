import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACCESSORIES, ACCESSORY_IMAGES, PARTNER_LINKS } from "../data/accessories.mjs";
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

test("a product and its page come together, and the page is Thomann's for every country", () => {
  for (const e of ACCESSORIES) {
    assert.equal(e.product === null, e.link === null, e.id);
    if (e.link) assert.match(e.link, /^https:\/\/www\.thomann\.de\/intl\/[\w.-]+\.htm$/, e.id);
  }
});

test("a picture comes with a product and its page, from the shop's picture server", () => {
  assert.equal(new URL(ACCESSORY_IMAGES).origin, "https://thumbs.static-thomann.de");
  const pictured = ACCESSORIES.filter(e => e.image !== null);
  assert.deepEqual(pictured, ACCESSORIES.filter(e => e.product));
  for (const e of pictured) {
    assert.ok(e.product && e.link, e.id);
    assert.ok(e.image.startsWith(ACCESSORY_IMAGES), e.id);
    assert.match(e.image.slice(ACCESSORY_IMAGES.length), /^\d+\.jpg$/, e.id);
  }
  const images = pictured.map(e => e.image);
  assert.equal(new Set(images).size, images.length);
});

test("no link carries a partner code while the page does not call them advertising", () => {
  assert.equal(PARTNER_LINKS, false);
  assert.deepEqual(ACCESSORIES.filter(e => e.link && new URL(e.link).search).map(e => e.id), []);
});
