import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp } from "./harness.mjs";
import { wav, file } from "../support/sample-file.mjs";
import { parseSampleFile } from "../../src/sample-file.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

async function open(slots = { 500: "Kick", 501: "Snare", 502: "Hat" }) {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file(slots)));
  await page.locator(".cee-sf-row").first().waitFor();
  return page;
}
const rows = page => page.locator(".cee-sf-row .cee-sf-name").allTextContents();
const saved = (page, click) => h.download(page, click);

test("the tab is in the sidebar, says to restart the device, and lists the samples of an opened file", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Dateien");
  assert.match(await page.locator("#cee-sampleset").textContent(), /nur beim Start/);
  assert.deepEqual(await rows(page), ["Kick", "Snare", "Hat"]);
  assert.deepEqual(await page.locator(".cee-sf-nr").allTextContents(), ["501", "502", "503"]);
  assert.match(await page.locator("#cee-sf-summary").textContent(), /^3 Samples/);
  assert.match(await page.locator(".cee-sf-row").first().textContent(), /48 kHz, 16 Bit, Mono/);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true, "nothing to save yet");
  assert.deepEqual(page.errors, []);
});

test("both files come in through the design's upload fields, and the intro reads as one paragraph", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  assert.equal(await page.locator("#cee-sampleset .ui-dropzone #cee-sf-file").count(), 1);
  assert.equal(await page.locator("#cee-sf-wav").isDisabled(), true, "WAVs only once a file is open");
  assert.equal(await page.locator("#cee-sf-wav").evaluate(i => i.closest(".cee-dropzone-wrap").hidden), true);
  assert.equal(await page.locator("#cee-sf-list").isHidden(), true, "no empty list frame before a file is open");
  assert.equal(await page.locator(".cee-sf-intro").evaluate(p => getComputedStyle(p).display), "block");
  assert.equal(await page.locator(".cee-sf-intro code").evaluate(c => getComputedStyle(c).display), "inline");
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file({ 500: "Kick" })));
  await page.locator(".cee-sf-row").first().waitFor();
  assert.equal(await page.locator("#cee-sampleset .ui-dropzone #cee-sf-wav").isEnabled(), true);
  assert.equal(await page.locator(".cee-sf-row .ui-row-title").textContent(), "Kick");
});

test("a file that is no e2sSample.all is refused with a toast and the list stays empty", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  await page.setInputFiles("#cee-sf-file", h.file("bad.all", new Uint8Array(5000)));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "e2s sample all" }).waitFor();
  assert.equal(await page.locator(".cee-sf-row").count(), 0);
  assert.equal(await page.locator("#cee-sf-wav").isDisabled(), true);
});

test("removing marks the row, can be taken back, and the saved file has no gap", async () => {
  const page = await open({ 500: "A", 501: "B", 502: "C", 503: "D" });
  await page.click("[data-slot='502']");
  assert.equal(await page.locator(".cee-sf-row[data-state=removed]").count(), 1);
  await page.click("[data-slot='502']");
  assert.equal(await page.locator(".cee-sf-row[data-state=removed]").count(), 0, "taken back");
  await page.click("[data-slot='502']");
  const bytes = await saved(page, () => page.click("#cee-sf-save"));
  const next = parseSampleFile(bytes);
  assert.deepEqual(next.samples.map(s => s.name), ["A", "C", "D"]);
  assert.ok(next.samples.every(s => s.problem === null));
  assert.equal(next.samples.at(-1).offset + next.samples.at(-1).length, bytes.length, "the file ends where the last sample does");
  await page.locator("#app-toasts .cee-toast", { hasText: "nur beim Start" }).waitFor();
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true, "the saved file is the new base");
  assert.deepEqual(await rows(page), ["A", "C", "D"]);
});

test("adding a WAV takes the first free user slot and the file name; save writes it behind the old samples", async () => {
  const page = await open();
  const old = readFileSync(h.file("e2sSample.all", file({ 500: "Kick", 501: "Snare", 502: "Hat" })));
  await page.setInputFiles("#cee-sf-wav", h.file("Dose.wav", wav({ frames: 120 })));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  assert.deepEqual(await rows(page), ["Kick", "Snare", "Hat", "Dose"]);
  assert.equal(await page.locator(".cee-sf-row[data-state=new] .cee-sf-nr").textContent(), "504");
  const bytes = await saved(page, () => page.click("#cee-sf-save"));
  assert.deepEqual(Array.from(bytes.subarray(0, old.length)).slice(4096), Array.from(old.subarray(4096)), "what was there is untouched");
  assert.equal(parseSampleFile(bytes).samples.at(-1).name, "Dose");
});

test("a WAV the Electribe cannot take is refused with the reason", async () => {
  const page = await open();
  await page.setInputFiles("#cee-sf-wav", h.file("eight.wav", wav({ bits: 8 })));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "8 Bit geht nicht" }).waitFor();
  assert.equal(await page.locator(".cee-sf-row[data-state=new]").count(), 0);
  await page.setInputFiles("#cee-sf-wav", h.file("float.wav", wav({ tagNo: 3, bits: 32 })));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "kein PCM" }).waitFor();
});

test("Änderungen verwerfen puts the list back", async () => {
  const page = await open();
  await page.click("[data-slot='501']");
  await page.setInputFiles("#cee-sf-wav", h.file("x.wav", wav()));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  await page.click("#cee-sf-reset");
  assert.deepEqual(await rows(page), ["Kick", "Snare", "Hat"]);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true);
});

test("removing a new row drops it; remove one and add one in a single save", async () => {
  const page = await open();
  await page.setInputFiles("#cee-sf-wav", h.file("N.wav", wav()));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  await page.click(".cee-sf-row[data-state=new] [data-slot]");
  assert.equal(await page.locator(".cee-sf-row[data-state=new]").count(), 0);
  await page.click("[data-slot='501']");
  await page.setInputFiles("#cee-sf-wav", h.file("N2.wav", wav()));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "N2"], [501, "Snare"], [502, "Hat"]], "the new sample takes the slot that was freed");
});

test("the page has no a11y blockers of its own: buttons are named, rows are a list", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-sf-list").evaluate(l => l.tagName), "UL");
  for (const b of await page.locator("#cee-sampleset button").all()) assert.ok(((await b.textContent()).trim() || await b.getAttribute("aria-label") || "").length > 0);
});

test("a sample below 501 moves to a free slot and back; a taken slot is refused", async () => {
  const page = await open({ 11: "Alt", 500: "Kick", 502: "Snare" });
  await page.click("[data-move='12']");
  const field = page.locator(".cee-sf-move input");
  assert.equal(await field.inputValue(), "502", "the first free slot");
  await field.fill("501");
  await field.press("Enter");
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "Platz 501 ist belegt" }).waitFor();
  await field.fill("502");
  await field.press("Enter");
  const moved = page.locator(".cee-sf-row[data-state=moved]");
  await moved.waitFor();
  assert.deepEqual(await rows(page), ["Kick", "Alt", "Snare"]);
  assert.match(await moved.textContent(), /Patterns, die 12 spielen, stellst du danach auf 502 um/);
  await moved.locator("[data-move]").click();
  assert.deepEqual(await rows(page), ["Alt", "Kick", "Snare"]);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true);
  await page.click("[data-move='12']");
  await field.press("Enter");
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "Kick"], [501, "Alt"], [502, "Snare"]]);
  assert.deepEqual(page.errors, []);
});

test("one list for red and blue: a 24-bit stereo WAV becomes 16-bit stereo, optimized too, and no Electribe has to be chosen", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-sampleset input[value=blue]").count(), 0);
  assert.equal(await page.locator("#cee-sf-blue-summary").isHidden(), true, "nothing about the blue without one");
  await page.setInputFiles("#cee-sf-wav", h.file("Deep.wav", wav({ frames: 90, bits: 24, channels: 2 })));
  const added = page.locator(".cee-sf-row[data-state=new]");
  await added.waitFor();
  assert.match(await added.textContent(), /48 kHz, 16 Bit, Stereo/);
  await page.locator("label.ui-switch", { has: page.locator("#cee-sf-optimize") }).click();
  await page.setInputFiles("#cee-sf-wav", h.file("Half.wav", wav({ frames: 90, bits: 24, channels: 2 })));
  await added.nth(1).waitFor();
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.slice(-2).map(s => [s.name, s.bits, s.channels, s.frames]), [["Deep", 16, 2, 90], ["Half", 16, 2, 45]]);
  assert.deepEqual(page.errors, []);
});
