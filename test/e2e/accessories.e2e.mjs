import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";
import { ACCESSORIES } from "../../data/accessories.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

test("Zubehör lists every entry in its group, with what to look out for, no link and no ad", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await page.click("#cee-tab-accessories");
  assert.equal(await page.locator("#cee-accessories h1").textContent(), "Electribe-Zubehör");
  assert.deepEqual(await page.locator("#cee-accessories h2").allTextContents(), ["Handy und Rechner", "Audio", "Sync und MIDI", "Strom", "Speicher", "Sonstiges"]);
  assert.equal(await page.locator("#cee-accessories .ui-card").count(), ACCESSORIES.length);
  assert.match(await page.locator("#cee-accessory-usb").textContent(), /Micro-USB-Buchse/);
  assert.equal(await page.locator("#cee-accessories .cee-accessory-care").count(), ACCESSORIES.length);
  assert.equal(await page.locator("#cee-accessories a").count(), 0);
  assert.equal(await page.locator("#cee-accessories-ad").count(), 0);
  assert.deepEqual(page.errors, []);
});

test("the page opens by its address and does not scroll sideways on a phone", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(`${h.url}#accessories`);
  await page.locator("#cee-accessory-bag").scrollIntoViewIfNeeded();
  assert.equal(await page.locator("#cee-accessory-bag").isVisible(), true);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
});

test("an entry with a link shows it as advertising, and the notice stands at the top of the page", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#accessories`);
  await page.evaluate(async () => {
    const { accessoriesPage } = await import("/app/accessories.mjs");
    const { ACCESSORIES: entries } = await import("/data/accessories.mjs");
    accessoriesPage(document.querySelector("#cee-accessories"), entries.map(e => (e.id === "usb" ? { ...e, link: "https://example.com/usb" } : e)));
  });
  assert.match(await page.locator("#cee-accessories-ad").textContent(), /^Werbung: /);
  assert.equal(await page.locator("#cee-accessories a").count(), 1);
  const link = page.locator("#cee-accessory-usb a");
  assert.equal(await link.textContent(), "Angebot ansehen (Werbung)");
  assert.match(await link.getAttribute("rel"), /\bsponsored\b/);
});
