import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp } from "./harness.mjs";
import { wav, file } from "../support/sample-file.mjs";
import { parseSampleFile, recordFields } from "../../src/sample-file.mjs";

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
const rows = page => page.locator(".cee-sf-row .cee-sf-name input").evaluateAll(list => list.map(i => i.value));
const slots = page => page.locator(".cee-sf-row .cee-sf-nr input").evaluateAll(list => list.map(i => i.value));
/** The row on a slot as the page shows it (501 to 999), and an entry of its menu. */
const row = (page, slot) => page.locator(`.cee-sf-table tr[data-slot="${slot - 1}"]`);
const menu = async (page, slot, entry) => { await row(page, slot).locator(".cee-sf-menu-cell button").click(); await page.getByRole("menuitem", { name: entry }).click(); };
const saved = (page, click) => h.download(page, click);

test("the tab is in the sidebar, says to restart the device, and lists the samples of an opened file", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  assert.match(await page.locator(".cee-sf-intro").textContent(), /nur beim Start/);
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file({ 500: "Kick", 501: "Snare", 502: "Hat" })));
  await page.locator(".cee-sf-row").first().waitFor();
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Dateien");
  assert.deepEqual(await rows(page), ["Kick", "Snare", "Hat"]);
  assert.deepEqual(await slots(page), ["501", "502", "503"]);
  assert.match(await page.locator("#cee-sf-summary").textContent(), /^3 Samples/);
  assert.match(await page.locator(".cee-sf-row").first().textContent(), /48 kHz, 16 Bit, Mono/);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true, "nothing to save yet");
  assert.deepEqual(page.errors, []);
});

test("the page starts with the upload field alone; an open file brings the tools and the table", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  assert.equal(await page.locator("#cee-sampleset .ui-dropzone #cee-sf-file").count(), 1);
  assert.equal(await page.locator("#cee-sf-wav").isDisabled(), true, "WAVs only once a file is open");
  for (const id of ["#cee-sf-loop", "#cee-sf-search", "#cee-sf-summary", "#cee-sf-open", "#cee-sf-list"]) assert.equal(await page.locator(id).isHidden(), true, id);
  assert.equal(await page.locator(".cee-sf-intro").evaluate(p => getComputedStyle(p).display), "block");
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file({ 500: "Kick" })));
  await page.locator(".cee-sf-row").first().waitFor();
  assert.equal(await page.locator("#cee-sampleset .ui-dropzone").isHidden(), true);
  for (const id of ["#cee-sf-loop", "#cee-sf-search", "#cee-sf-summary", "#cee-sf-open"]) assert.equal(await page.locator(id).isVisible(), true, id);
});

test("a file that is no e2sSample.all is refused with a toast and the list stays empty", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sampleset`);
  await page.setInputFiles("#cee-sf-file", h.file("bad.all", new Uint8Array(5000)));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "e2s sample all" }).waitFor();
  assert.equal(await page.locator(".cee-sf-row").count(), 0);
  assert.equal(await page.locator("#cee-sf-wav").isDisabled(), true);
});

test("removing frees the slot, undo and redo take it back and forth, and the saved file has no gap", async () => {
  const page = await open({ 500: "A", 501: "B", 502: "C", 503: "D" });
  await menu(page, 502, "Entfernen");
  assert.deepEqual(await rows(page), ["A", "C", "D"]);
  assert.match(await row(page, 502).textContent(), /frei/);
  await page.click("#cee-sf-undo");
  assert.deepEqual(await rows(page), ["A", "B", "C", "D"]);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), true, "nothing left to save");
  await page.click("#cee-sf-redo");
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
  assert.equal(await page.locator(".cee-sf-row[data-state=new] .cee-sf-nr input").inputValue(), "504");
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
  await menu(page, 501, "Entfernen");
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
  await menu(page, 504, "Entfernen");
  assert.equal(await page.locator(".cee-sf-row[data-state=new]").count(), 0);
  await menu(page, 501, "Entfernen");
  await page.setInputFiles("#cee-sf-wav", h.file("N2.wav", wav()));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "N2"], [501, "Snare"], [502, "Hat"]], "the new sample takes the slot that was freed");
});

test("every control of the table has a name, and its rows are rows for a screen reader", async () => {
  const page = await open();
  assert.equal(await page.getByRole("row").count(), await page.locator(".cee-sf-table tr").count());
  for (const b of await page.locator("#cee-sampleset button").all()) assert.ok(((await b.textContent()).trim() || await b.getAttribute("aria-label") || "").length > 0);
  for (const f of await page.locator(".cee-sf-table :is(input, select)").all()) assert.ok(await f.getAttribute("aria-label"));
});

test("a new number in the slot field moves a sample, a taken one swaps two, and a sample below 501 needs a free slot", async () => {
  const page = await open({ 11: "Alt", 500: "Kick", 502: "Snare" });
  const move = async (from, to) => { const field = row(page, from).locator(".cee-sf-nr input"); await field.fill(String(to)); await field.press("Enter"); };
  await move(12, 501);
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "Platz 501 ist belegt" }).waitFor();
  await move(12, 502);
  await page.locator("#app-toasts .cee-toast", { hasText: "Patterns, die 12 spielen, stellst du danach auf 502 um" }).waitFor();
  assert.deepEqual(await rows(page), ["Kick", "Alt", "Snare"]);
  assert.match(await row(page, 502).textContent(), /vorher auf 12/);
  await move(501, 503);
  await page.locator("#app-toasts .cee-toast", { hasText: "501 und 503 sind getauscht" }).waitFor();
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "Snare"], [501, "Alt"], [502, "Kick"]]);
  assert.deepEqual(page.errors, []);
});

test("a row dragged by its grip onto a free slot moves there", async () => {
  const page = await open();
  await row(page, 504).scrollIntoViewIfNeeded();
  const [grip, target] = [await row(page, 501).locator(".cee-sf-grip").boundingBox(), await row(page, 504).boundingBox()];
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await page.mouse.down();
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 4 });
  assert.equal(await row(page, 504).evaluate(r => r.classList.contains("cee-sf-drop")), true);
  await page.mouse.up();
  await page.locator(".cee-sf-row[data-state=moved]").waitFor();
  assert.deepEqual([await slots(page), await rows(page)], [["502", "503", "504"], ["Snare", "Hat", "Kick"]]);
});

test("name, category, tune, level and one shot are changed in the row; a click right out of a field counts", async () => {
  const page = await open();
  const kick = row(page, 501);
  await kick.locator(".cee-sf-name input").fill("Wumms");
  await row(page, 502).locator(".cee-sf-level input").click();
  assert.equal(await row(page, 502).locator(".cee-sf-level input").isChecked(), true);
  await kick.locator("select").selectOption({ label: "Loop" });
  await kick.locator(".cee-sf-tune input").fill("-99");
  await kick.locator(".cee-sf-tune input").press("Tab");
  assert.equal(await kick.locator(".cee-sf-tune input").inputValue(), "-63");
  await kick.locator(".cee-sf-shot input").uncheck();
  assert.equal(await kick.getAttribute("data-state"), "edited");
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.equal(next.samples[0].name, "Wumms");
  assert.deepEqual(next.samples.map(s => recordFields(s.record.bytes)), [
    { category: 15, tune: -63, level: false, oneShot: false }, { category: 2, tune: 0, level: true, oneShot: true }, { category: 2, tune: 0, level: false, oneShot: true },
  ]);
  assert.deepEqual(page.errors, []);
});

test("a free slot takes the WAVs picked for it, the next ones go on the free slots behind it", async () => {
  const page = await open({ 500: "Kick", 503: "Hat" });
  const chooser = page.waitForEvent("filechooser");
  await row(page, 503).getByRole("button", { name: "WAV auf Platz 503 legen" }).click();
  await (await chooser).setFiles([h.file("A.wav", wav()), h.file("B.wav", wav())]);
  await row(page, 505).locator(".cee-sf-play").waitFor();
  assert.deepEqual([await slots(page), await rows(page)], [["501", "503", "504", "505"], ["Kick", "A", "Hat", "B"]]);
});

test("a long list shows a part, and the free slots behind it are there all the same", async () => {
  const page = await open(Object.fromEntries(Array.from({ length: 120 }, (_, i) => [500 + i, `S${i}`])));
  assert.equal((await rows(page)).length, 100);
  assert.equal(await row(page, 621).getByRole("button").isVisible(), true);
  await page.click("#cee-sf-more");
  assert.equal((await rows(page)).length, 120);
  assert.equal(await page.locator("#cee-sf-more").count(), 0);
});

test("on a phone a tap opens the values in a window, a long press picks samples and further taps add to them", async () => {
  const page = await open({ 500: "Kick", 503: "Hat" });
  await page.setViewportSize({ width: 390, height: 844 });
  const name = slot => row(page, slot).locator(".cee-sf-title");
  const detail = page.locator("#cee-sf-detail");
  assert.equal(await row(page, 501).locator(".cee-sf-category select").isVisible(), false);
  assert.equal(await page.locator("#cee-sf-save").isVisible(), false);
  await name(501).click();
  await detail.getByRole("combobox").selectOption({ label: "Snare" });
  await detail.getByRole("textbox").fill("Neu");
  await page.keyboard.press("Escape");
  await detail.waitFor({ state: "detached" });
  assert.deepEqual([await rows(page), await row(page, 501).locator(".cee-sf-category select").inputValue()], [["Neu", "Hat"], "3"], "Escape keeps what was typed");
  assert.equal(await page.locator("#cee-sf-save").isVisible(), true);
  await name(501).click({ delay: 700 });
  assert.equal(await detail.count(), 0);
  await name(504).click();
  assert.match(await page.locator("#cee-sf-batch").innerText(), /2 ausgewählt/);
  assert.equal(await detail.count(), 0);
  await page.getByRole("button", { name: "Auswahl aufheben" }).click();
  await page.click("#cee-sf-page-menu");
  assert.deepEqual(await page.getByRole("menuitem").allTextContents(), ["Datei öffnen", "Loop schneiden…", "Alle auswählen", "Änderungen verwerfen"]);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
});

test("the window of a sample moves it to another slot and removes it", async () => {
  const page = await open({ 500: "Kick", 503: "Hat" });
  const detail = page.locator("#cee-sf-detail");
  await row(page, 501).locator(".cee-sf-format").click();
  await detail.getByRole("spinbutton", { name: /^Platz/ }).fill("510");
  await detail.getByRole("button", { name: "Schließen" }).click();
  assert.deepEqual([await slots(page), await rows(page)], [["504", "510"], ["Hat", "Kick"]]);
  await row(page, 504).locator(".cee-sf-format").click();
  await detail.getByRole("button", { name: "Entfernen" }).click();
  assert.deepEqual(await rows(page), ["Kick"]);
});

test("search and category narrow the list; picked samples get one category or go away together", async () => {
  const page = await open();
  await page.fill("#cee-sf-search", "sn");
  assert.deepEqual(await rows(page), ["Snare"]);
  assert.equal(await page.locator(".cee-sf-free").count(), 0, "free slots only in the whole list");
  await page.fill("#cee-sf-search", "nichts");
  assert.equal(await page.locator("#cee-sf-none").isVisible(), true);
  await page.fill("#cee-sf-search", "");
  await page.check("#cee-sf-all");
  await page.locator("#cee-sf-batch select").selectOption({ label: "FX" });
  await page.selectOption("#cee-sf-category", { label: "FX" });
  assert.equal((await rows(page)).length, 3);
  await page.locator("#cee-sf-batch").getByRole("button", { name: "Entfernen" }).click();
  assert.deepEqual(await rows(page), []);
  assert.equal(await page.locator("#cee-sf-batch").isHidden(), true);
});

test("a sample is saved as a WAV that brings its settings back, and one is replaced on its slot", async () => {
  const page = await open();
  await row(page, 502).locator(".cee-sf-tune input").fill("5");
  await row(page, 502).locator(".cee-sf-tune input").press("Tab");
  const out = await saved(page, () => menu(page, 502, "Als WAV speichern"));
  const chooser = page.waitForEvent("filechooser");
  await menu(page, 503, "Sample ersetzen");
  await (await chooser).setFiles(h.file("Neu.wav", out));
  await page.locator(".cee-sf-row[data-state=new]").waitFor();
  assert.deepEqual(await rows(page), ["Kick", "Snare", "Neu"]);
  assert.equal(await row(page, 503).locator(".cee-sf-tune input").inputValue(), "5");
});

test("play turns into stop and back when the sample is over", async () => {
  const page = await open();
  await page.setInputFiles("#cee-sf-wav", h.file("Lang.wav", wav({ frames: 24000 })));
  const button = row(page, 504).locator(".cee-sf-play");
  await button.click();
  await page.getByRole("button", { name: "Lang anhalten" }).waitFor();
  await page.getByRole("button", { name: "Lang abspielen" }).waitFor();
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
  await page.setInputFiles("#cee-sf-wav", h.file("Half.wav", wav({ frames: 90, bits: 24, channels: 2 })));
  await added.nth(1).waitFor();
  await menu(page, 505, /^Speicher halbieren/);
  assert.equal(await row(page, 505).locator(".cee-sf-tune input").inputValue(), "-12");
  const next = parseSampleFile(await saved(page, () => page.click("#cee-sf-save")));
  assert.deepEqual(next.samples.slice(-2).map(s => [s.name, s.bits, s.channels, s.frames]), [["Deep", 16, 2, 90], ["Half", 16, 2, 45]]);
  assert.deepEqual(page.errors, []);
});
