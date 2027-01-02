/** Stem Extractor and Sample Generator with the app's side played by support/ai-app.mjs: no model is loaded and none runs. */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";
import { aiApp } from "./support/ai-app.mjs";
import { severeViolations } from "./support/axe.mjs";
import { aiStatus } from "../support/ai-status.mjs";
import { drumTrack } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

async function open(hash, status, results) {
  const page = await h.page();
  await aiApp(page, aiStatus(status), results);
  await page.goto(`${h.url}#${hash}`);
  await page.locator(`#cee-area-${hash} h1`).first().waitFor({ state: "attached" });
  return page;
}
const asked = (page, command) => page.evaluate(name => window.__ai.asked.filter(([c]) => c === name).map(([, args]) => args), command);
const toast = (page, text) => page.locator("#app-toasts .cee-toast", { hasText: text }).waitFor();
const song = () => h.file("Mein Track.wav", toWav16(drumTrack(125, 8, 1)));
/** Writes the description instead of picking it. */
async function describe(page, text) {
  await page.click("#cee-sample-ai-text-card");
  await page.fill("#cee-sample-ai-prompt", text);
  await page.click("#cee-sample-ai-next");
}
/** Picks an entry of the menu on the card of a sound. */
const fromMenu = async (card, entry) => {
  await card.getByRole("button", { name: "Weitere Aktionen" }).click();
  await card.page().getByRole("menuitem", { name: entry }).click();
};
const made = (page, count) => page.waitForFunction(want => document.querySelectorAll("#cee-sample-ai-new .cee-sound").length === want && !document.querySelector("#cee-sample-ai-go").disabled, count);
async function split(page) {
  await page.setInputFiles("#cee-stems-file", song());
  await page.click("#cee-stems-go");
}
const wavShape = bytes => { const v = new DataView(bytes.buffer, bytes.byteOffset); return { channels: v.getUint16(22, true), seconds: v.getUint32(40, true) / v.getUint32(28, true) }; };

test("the phone lists both pages, splits a song and makes a sample", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => { window.__GELUMPE_MOBILE = { version: "0.0.0", platform: "android" }; });
  await aiApp(page, aiStatus({ ram: 12, engine: "litert-app", installed: ["stems-4", "sound-sfx"] }));
  await page.goto(`${h.url}#stems`);
  await split(page);
  await page.locator("#cee-stems-play:enabled").waitFor();
  assert.equal(await page.locator("#cee-tab-stems").count(), 1);
  await page.goto(`${h.url}#sample-ai`);
  await page.locator("#cee-sample-ai-mode").waitFor();
  assert.equal(await page.locator("#cee-sample-ai-mode [role=radio]:visible").count(), 2, "no model of the phone makes loops");
  await describe(page, "short kick");
  await page.click("#cee-sample-ai-go");
  await made(page, 4);
  assert.equal(await page.locator("#cee-samples-change").isVisible(), false, "with one model there is nothing to change");
  await page.click("#cee-samples-drop");
  await page.getByRole("dialog").getByRole("button", { name: "Löschen" }).click();
  await page.locator("#cee-samples-model", { hasText: "noch nicht heruntergeladen" }).waitFor();
  assert.deepEqual(await asked(page, "ai_remove"), [{ model: "sound-sfx" }]);
  await page.goto(`${h.url}#baukasten`);
  await page.locator("#cee-studio-card-stems").waitFor();
  await page.locator("#cee-studio-card-sample-ai").waitFor();
});

test("the website lists neither page", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#stems`);
  await page.locator("#cee-tab-sample-editor").waitFor();
  assert.equal(await page.locator("#cee-tab-stems, #cee-tab-sample-ai, #cee-tab-generated").count(), 0);
  await page.goto(`${h.url}#baukasten`);
  await page.locator("#cee-studio-card-editor").waitFor();
  assert.equal(await page.locator("#cee-studio-card-stems, #cee-studio-card-sample-ai").count(), 0);
});

test("a missing model is asked for, a load can be stopped and gone on with, and the song is split right after it", async () => {
  const page = await open("stems", { ram: 32, free: 50 });
  await page.locator("#cee-stems-model", { hasText: "4 Spuren: Gesang, Schlagzeug, Bass und Rest. Das Modell ist noch nicht heruntergeladen" }).waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-stems-go");
  await page.getByText("Wähl zuerst einen Song.").waitFor();
  await split(page);
  await page.getByRole("dialog").getByRole("button", { name: "Abbrechen" }).click();
  assert.deepEqual(await asked(page, "ai_install"), []);
  await page.evaluate(() => { window.__ai.hold = true; });
  await page.click("#cee-stems-go");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-ai-load-go");
  await page.locator("#cee-stems-job .ui-progress").waitFor();
  assert.equal(await page.locator("#cee-stems-go").isVisible(), false);
  await page.evaluate(() => { window.__ai.status.install.done = window.__ai.status.install.total / 2; });
  await page.click("#cee-stems-stop");
  await page.click("#cee-stems-go");
  await page.locator("#cee-ai-load-go", { hasText: "Weiter laden" }).waitFor();
  await page.evaluate(() => { window.__ai.hold = false; });
  await page.click("#cee-ai-load-go");
  await page.locator("#cee-stems-song").waitFor();
  assert.equal(await page.locator("#cee-stems-title").textContent(), "Mein Track");
  assert.deepEqual(page.errors, []);
});

test("another model is picked in a dialog, and one is deleted there", async () => {
  const page = await open("stems", { installed: ["stems-4"] });
  await page.click("#cee-stems-change");
  await page.locator("#cee-ai-pick-stems-4[aria-pressed=true]", { hasText: "Passt am besten. Heruntergeladen" }).waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-ai-pick-stems-2");
  assert.equal(await page.locator("dialog[open]").count(), 0);
  await page.locator("#cee-stems-model", { hasText: "2 Spuren" }).waitFor();
  await page.click("#cee-stems-change");
  await page.getByRole("button", { name: "4 Spuren löschen", exact: true }).click();
  await page.getByRole("button", { name: "4 Spuren wirklich löschen" }).click();
  await page.locator("#cee-ai-pick-stems-4", { hasText: "Heruntergeladen" }).waitFor({ state: "detached" });
  assert.deepEqual(await asked(page, "ai_remove"), [{ model: "stems-4" }]);
  assert.deepEqual(page.errors, []);
});

test("a load that fails says why and starts nothing", async () => {
  const page = await open("stems", {});
  await split(page);
  await page.evaluate(() => { window.__ai.fail = "network"; });
  await page.click("#cee-ai-load-go");
  await toast(page, "Die Verbindung ist abgebrochen.");
  await page.locator("#cee-stems-go:enabled").waitFor();
  assert.deepEqual(await asked(page, "ai_start"), []);
});

test("a weak computer is told what is too large for it", async () => {
  const page = await open("sample-ai", { ram: 8, engine: "litert" });
  await describe(page, "x");
  await page.click("#cee-samples-change");
  await page.locator("#cee-ai-pick-sound-medium:disabled", { hasText: "braucht 16 GB Arbeitsspeicher, hier sind es 8 GB" }).waitFor();
  await page.locator("#cee-ai-pick-sound-sfx", { hasText: "Passt am besten" }).waitFor();
});

test("a song is split, opens on the mixer, and its tracks and the mix are saved", async () => {
  const page = await open("stems", { installed: ["stems-4"] });
  await split(page);
  await page.locator("#cee-stems-song").waitFor();
  assert.equal(await page.locator("#cee-stems-title").textContent(), "Mein Track");
  assert.match(await page.locator("#cee-stems-song .muted").first().textContent(), /12[45] BPM/);
  const [{ order }] = await asked(page, "ai_start");
  assert.equal(order.model, "stems-4");
  await page.locator("#cee-stems-song .muted", { hasText: /BPM · .+-(Dur|Moll)\s·\s[A-H]#?\d$/ }).first().waitFor();
  const sent = await page.evaluate(() => window.__ai.song) / 4;
  assert.ok(Math.abs(sent - 8 * 44100) < 10, `the whole song goes over as 16 bit stereo at 44100 Hz: ${sent} frames`);
  assert.deepEqual(await page.locator(".cee-stems-name").allTextContents(), ["Gesang", "Schlagzeug", "Bass", "Rest"]);
  await page.locator("#cee-stems-play:enabled").waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.getByRole("button", { name: "Bass speichern" }).click();
  assert.equal(await page.locator("#cee-save-name").inputValue(), "Bass Mein Track");
  const one = await h.download(page, () => page.click('#cee-save [data-way="wav"]'));
  assert.deepEqual(wavShape(one), { channels: 2, seconds: 1 });
  // The toast about the saved track stands beside the button for the mix, not over it, in the smallest window too.
  const wide = page.viewportSize();
  await page.setViewportSize({ width: 900, height: 600 });
  await page.click("#cee-stems-save", { trial: true, timeout: 2000 });
  await page.setViewportSize(wide);
  await page.click("#cee-stems-save");
  const mix = await h.download(page, () => page.click('#cee-save [data-way="wav"]'));
  assert.equal(wavShape(mix).channels, 2);
  await page.click("#cee-stems-play");
  await page.locator("#cee-stems-play[title=Pause]").waitFor();
  await page.click("#cee-tab-sample-editor");
  await page.click("#cee-tab-stems");
  await page.locator("#cee-stems-play[title=Abspielen]").waitFor();
  for (const mute of await page.locator(".cee-stems-channel button").all()) await mute.click();
  await page.click("#cee-stems-save");
  await toast(page, "Alle Spuren sind stumm.");
  assert.deepEqual(page.errors, []);
});

test("a track goes on to the editor, a song leaves the list when it is deleted", async () => {
  const page = await open("stems", { installed: ["stems-2"] }, { stems: [{ id: "1", title: "Alter Song", model: "stems-2", created: 1.7e12, took: 9000, seconds: 6, bpm: 97.4, bytes: 2e6, stems: ["vocals", "accompaniment"] }] });
  await page.locator(".cee-stems-open", { hasText: "Alter Song" }).click();
  await page.locator("#cee-stems-play:enabled").waitFor();
  await page.getByRole("button", { name: "Loop aus Begleitung schneiden" }).click();
  await page.locator("#cee-edit-result").waitFor();
  assert.match(await page.locator("#cee-edit-name").textContent(), /^Alter Song Begleitung/);
  assert.equal(await page.locator("#cee-edit-bpm").inputValue(), "97.4");
  await page.click("#cee-tab-stems");
  await page.click("#cee-stems-new");
  await page.getByRole("button", { name: "Alter Song löschen" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Löschen" }).click();
  await page.locator("#cee-stems-past").waitFor({ state: "hidden" });
});

test("a sound model asks for its licence once, and the page names Stability AI", async () => {
  const page = await open("sample-ai", {});
  await page.locator("#cee-ai-credit", { hasText: "Powered by Stability AI" }).waitFor();
  await describe(page, "short kick");
  await page.click("#cee-sample-ai-go");
  await page.locator("#cee-ai-load", { hasText: "Stability AI Community License" }).waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.getByRole("dialog").getByRole("button", { name: "Abbrechen" }).click();
  assert.deepEqual(await asked(page, "ai_install"), []);
  await page.click("#cee-sample-ai-go");
  await page.click("#cee-ai-load-go");
  await page.locator("#cee-sample-ai-new .cee-sound", { hasText: "short kick" }).first().waitFor();
  await made(page, 4);
  await page.click("#cee-samples-change");
  await page.click("#cee-ai-pick-sound-music");
  await page.click("#cee-sample-ai-go");
  await page.locator("#cee-ai-load").waitFor();
  assert.equal(await page.locator("#cee-ai-load", { hasText: "License" }).count(), 0);
});

test("a description becomes a sound to hear and save", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] });
  await describe(page, "");
  await page.getByText("Beschreib, was zu hören sein soll.").waitFor();
  await page.fill("#cee-sample-ai-prompt", "tiny click");
  await page.click("#cee-sample-ai-next");
  assert.equal(await page.textContent("output[for=cee-sample-ai-seconds]"), "5 s");
  const filled = await page.$eval("#cee-sample-ai-seconds", at => [parseFloat(at.style.getPropertyValue("--fill")), (at.value - at.min) / (at.max - at.min) * 100]);
  assert.ok(Math.abs(filled[0] - filled[1]) < 0.01, filled.join(" "));
  await page.locator("#cee-sample-ai-seconds").fill("2");
  await page.click("#cee-sample-ai-go");
  await made(page, 4);
  const sound = page.locator("#cee-sample-ai-new .cee-sound", { hasText: "tiny click" }).first();
  await sound.waitFor();
  const [{ order }] = await asked(page, "ai_start");
  assert.deepEqual([order.model, order.title, order.seconds, Number.isInteger(order.seed)], ["sound-sfx", "tiny click", 2, true]);
  await sound.locator(".ui-player-toggle").click();
  await sound.locator(".ui-player-toggle[title=Pause]").waitFor();
  assert.deepEqual(await severeViolations(page), []);
  const wav = await h.download(page, () => fromMenu(sound, "Als WAV speichern"));
  assert.equal(wavShape(wav).seconds, 2);
  assert.deepEqual(page.errors, []);
});

test("picked and typed words make four sounds, more of them, and come back from a sound", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx", "sound-music"] });
  const chip = (group, value) => page.locator(`#cee-sample-ai-${group} [data-value=${value}]`);
  const orders = async () => (await asked(page, "ai_start")).map(({ order }) => order);
  await page.click("#cee-sample-ai-shot-card");
  await chip("shot", "kick").click();
  await chip("styles", "hardtek").click();
  await page.click("#cee-sample-ai-next");
  await chip("words", "soft").click();
  await chip("words", "hard").click();
  assert.equal(await chip("words", "soft").getAttribute("aria-pressed"), "false", "hard and soft do not go together");
  await page.fill("#cee-sample-ai-words-own", "rubbery");
  await page.keyboard.press("Enter");
  await page.fill("#cee-sample-ai-words-own", "tape");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-sample-ai-next");
  assert.equal(await page.textContent("#cee-sample-ai-name"), "Kick · Hardtek · hart, rubbery, tape");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-sample-ai-go");
  await made(page, 4);
  const first = await orders();
  assert.equal(first.length, 4);
  assert.deepEqual([first[0].model, first[0].seconds, first[0].title], ["sound-sfx", 1, "TrackType: SFX, a single hardtek free tekno kick drum one-shot, hard hitting, rubbery, tape"]);
  assert.equal(new Set(first.map(({ seed }) => seed)).size, 4);

  for (let i = 0; i < 4; i++) await page.click("#cee-sample-ai-back");
  assert.equal(await page.locator("#cee-sample-ai-newest").isVisible(), false, "the questions stand alone");
  await page.click("#cee-sample-ai-loop-card");
  await page.fill("#cee-sample-ai-loop-own", "didgeridoo");
  await page.keyboard.press("Enter");
  await page.click("#cee-sample-ai-next");
  await page.click("#cee-sample-ai-next");
  await page.fill("#cee-sample-ai-bpm", "150");
  await page.click("#cee-sample-ai-go");
  await page.locator("#cee-sample-ai-new .cee-sound", { hasText: "didgeridoo" }).nth(3).waitFor();
  await made(page, 4);
  const loop = (await orders())[4];
  assert.deepEqual([loop.model, loop.seconds], ["sound-music", 7], "four bars at 150 BPM");
  assert.match(loop.title, /^TrackType: Instrument, Genre: .*, a solo didgeridoo loop, .*, 150 BPM$/);

  await page.click("#cee-sample-ai-all");
  const kick = page.locator("#cee-sounds-list .cee-sound", { hasText: "Kick · Hardtek · hart, rubbery, tape" }).first();
  await fromMenu(kick, "Mehr davon");
  await page.waitForFunction(() => window.__ai.results.samples.length === 12);
  await made(page, 4);
  const more = (await orders())[8];
  assert.deepEqual([more.title, more.seconds, more.model], [first[0].title, 1, "sound-sfx"]);
  await kick.waitFor({ state: "attached" });
  await fromMenu(page.locator("#cee-sample-ai-new .cee-sound").first(), "Beschreibung übernehmen");
  assert.equal(await chip("shot", "kick").getAttribute("aria-pressed"), "true");
  await page.click("#cee-sample-ai-next");
  await page.click("#cee-sample-ai-next");
  await page.click("#cee-sample-ai-words [data-own=rubbery]");
  for (let i = 0; i < 3; i++) await page.click("#cee-sample-ai-back");
  await page.click("#cee-sample-ai-text-card");
  assert.equal(await page.inputValue("#cee-sample-ai-prompt"), "TrackType: SFX, a single hardtek free tekno kick drum one-shot, hard hitting, tape");
  assert.deepEqual(page.errors, []);
});

test("cancelling stops the sounds that were still to come", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] });
  await describe(page, "x");
  await page.click("#cee-sample-ai-go");
  await page.locator("#cee-sample-ai-new .cee-sound").first().waitFor();
  await page.click("#cee-samples-stop");
  await page.locator("#cee-sample-ai-go:enabled").waitFor();
  const before = (await asked(page, "ai_start")).length;
  await page.waitForTimeout(1500);
  assert.equal((await asked(page, "ai_start")).length, before);
  assert.ok(before < 4);
});

const sounds = count => Array.from({ length: count }, (_, i) => ({ id: String(1700000000100 - i), title: i % 3 ? `hit ${i}` : `a long description of a metallic hit in an empty hall with a slow tail and some noise, number ${i}`, model: "sound-sfx", created: 1700000000100 - i, took: 1100, seconds: 1, bytes: 176444, seed: i }));

test("all sounds have a page with a search, and more come while it is scrolled", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] }, { samples: sounds(60) });
  await describe(page, "x");
  await page.locator("#cee-sample-ai-new .cee-sound").waitFor();
  await page.click("#cee-sample-ai-all");
  const cards = page.locator("#cee-sounds-list .cee-sound");
  await cards.first().waitFor();
  assert.ok(await cards.count() < 60);
  assert.deepEqual(await severeViolations(page), []);
  while (await cards.count() < 60) {
    const before = await cards.count();
    await cards.last().scrollIntoViewIfNeeded();
    await page.waitForFunction(count => document.querySelectorAll("#cee-sounds-list .cee-sound").length > count, before);
  }
  await page.fill("#cee-sounds-search", "Hall number 3");
  await page.waitForFunction(() => [...document.querySelectorAll("#cee-sounds-list .ui-player-title")].every(title => title.textContent.includes("number 3")));
  assert.equal(await cards.count(), 5);
  await page.fill("#cee-sounds-search", "snare");
  await page.locator("#cee-sounds-none", { hasText: "Dazu gibt es kein Sample." }).waitFor();
  await page.fill("#cee-sounds-search", "hit 1");
  await fromMenu(cards.first(), "Beschreibung übernehmen");
  assert.equal(await page.locator("#cee-sample-ai-prompt").inputValue(), "hit 1");
  assert.deepEqual(page.errors, []);
});

test("a made sound opens in the editor under its name, from the newest ones and from the page of all", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] }, { samples: sounds(3) });
  await describe(page, "x");
  for (const [list, count] of [["#cee-sample-ai-new", 1], ["#cee-sounds-list", 3]]) {
    if (count > 1) { await page.click("#cee-tab-sample-ai"); await page.click("#cee-sample-ai-all"); }
    const card = page.locator(`${list} .cee-sound`).nth(count - 1);
    const name = await card.locator(".ui-player-title").textContent();
    await card.getByRole("button", { name: "Im Editor öffnen" }).click();
    await page.locator("#cee-area-sample-editor").waitFor();
    await page.waitForFunction(want => !document.querySelector("#cee-edit-result").hidden && document.querySelector("#cee-edit-name").textContent === want, `${name.slice(0, 50).trim()}.wav`);
  }
  assert.deepEqual(page.errors, []);
});

test("clicking on in one place deletes one sound after the other, each with a second click", async () => {
  const made = sounds(12);
  const page = await open("generated", { installed: ["sound-sfx"] }, { samples: made });
  const cards = page.locator("#cee-sounds-list .cee-sound");
  const trash = card => card.getByRole("button", { name: "Sound löschen", exact: true });
  const tick = page.getByRole("button", { name: "Sound wirklich löschen" });
  await cards.nth(11).waitFor();
  await trash(cards.nth(0)).click();
  await tick.waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.keyboard.press("Escape");
  assert.equal(await tick.count(), 0);
  await trash(cards.nth(0)).click();
  await page.mouse.move(2, 2);
  assert.equal(await tick.count(), 0);
  assert.equal(await cards.count(), 12);

  // From the end of the page, where a shorter list would scroll the page.
  await page.evaluate(() => { for (let n = document.querySelector("#cee-sounds-list"); n; n = n.parentElement) n.scrollTop = n.scrollHeight; });
  await trash(cards.nth(8)).scrollIntoViewIfNeeded();
  const box = await trash(cards.nth(8)).boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let i = 0; i < 10; i++) { await page.mouse.down(); await page.mouse.up(); }
  assert.equal(await cards.count(), 8);
  assert.deepEqual((await asked(page, "ai_result_remove")).map(({ id }) => id), made.slice(8).map(({ id }) => id));
  assert.equal(await page.locator("dialog[open]").count(), 0);

  await trash(cards.nth(0)).focus();
  for (let i = 0; i < 16; i++) await page.keyboard.press("Enter");
  await cards.first().waitFor({ state: "detached" });
  assert.equal(await page.evaluate(() => document.activeElement.textContent), "Generierte Samples");
  assert.deepEqual(page.errors, []);
});

test("a sound the app could not delete comes back", async () => {
  const page = await open("generated", { installed: ["sound-sfx"] }, { samples: [{ id: "1700000000100", title: "hit", model: "sound-sfx", created: 1700000000100, took: 1100, seconds: 1, bytes: 176444, seed: 1 }] });
  await page.evaluate(() => {
    const { invoke } = window.__TAURI__.core;
    window.__TAURI__.core.invoke = async (command, ...rest) => { if (command === "ai_result_remove") throw "failed"; return invoke(command, ...rest); };
  });
  const sound = page.locator("#cee-sounds-list .cee-sound", { hasText: "hit" });
  await sound.getByRole("button", { name: "Sound löschen", exact: true }).dblclick();
  await page.locator("#app-toasts .cee-toast").waitFor();
  await sound.waitFor();
});

test("the sound output is open only while a sound plays", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] });
  await page.evaluate(() => {
    window.outputs = [];
    window.AudioContext = class extends window.AudioContext { constructor(...args) { super(...args); window.outputs.push(this); } };
  });
  const outputs = state => page.waitForFunction(want => window.outputs.map(o => o.state).join() === want, state);
  await describe(page, "tiny click");
  await page.locator("#cee-sample-ai-seconds").fill("1");
  await page.click("#cee-sample-ai-go");
  await made(page, 4);
  const sound = page.locator("#cee-sample-ai-new .cee-sound", { hasText: "tiny click" }).first();
  await sound.locator(".ui-player-time", { hasText: "0:00 / 0:01" }).waitFor();
  await outputs("");
  for (let i = 0; i < 2; i++) {
    await sound.locator(".ui-player-toggle").click();
    await outputs("running");
    await outputs("suspended");
  }
  assert.deepEqual(page.errors, []);
});

test("a job that fails says why and leaves the page ready for the next", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] });
  await page.evaluate(() => { window.__ai.fail = "memory"; });
  await describe(page, "x");
  await page.click("#cee-sample-ai-go");
  await toast(page, "Der Arbeitsspeicher hat nicht gereicht.");
  await page.locator("#cee-sample-ai-go:enabled").waitFor();
  assert.equal(await page.locator("#cee-sample-ai-job").isVisible(), false);
});

test("a sound of the editor and a sample of a catalogue go into the Stem Extractor, which starts at once", async () => {
  const page = await open("sample-editor", { installed: ["stems-4"] });
  await page.setInputFiles("#cee-edit-file", song());
  await page.locator("#cee-edit-result").waitFor();
  await page.click("#cee-edit-more");
  await page.getByRole("menuitem", { name: "Im Stem Extractor zerlegen" }).click();
  await page.locator("#cee-stems-title", { hasText: "Mein Track" }).waitFor();

  await page.click("#cee-tab-sample-catalog");
  await page.click("#cee-cat-new");
  await page.setInputFiles("#cee-add-files", h.file("Break.wav", toWav16(drumTrack(125, 4, 1), 48000)));
  await page.locator("#cee-sampleset .cee-sf-row .cee-sf-wave").first().click();
  const window = page.locator("#cee-sf-detail");
  await window.locator("#cee-cut-result").waitFor();
  await window.getByRole("button", { name: "Mehr zu Break" }).click();
  await page.getByRole("menuitem", { name: "Im Stem Extractor zerlegen" }).click();
  await page.locator("#cee-stems-title", { hasText: "Break" }).waitFor();
  assert.deepEqual((await asked(page, "ai_start")).map(({ order }) => order.title), ["Mein Track", "Break"]);
  assert.deepEqual(page.errors, []);
});

test("a track and a made sound go into a catalogue, the last one used is offered first", async () => {
  const song = { id: "1", title: "Alter Song", model: "stems-2", created: 1.7e12, took: 9000, seconds: 6, bpm: 97.4, bytes: 2e6, stems: ["vocals", "accompaniment"] };
  const page = await open("stems", { installed: ["stems-2", "sound-sfx"] }, { stems: [song] });
  await page.locator(".cee-stems-open", { hasText: "Alter Song" }).click();
  await page.locator("#cee-stems-play:enabled").waitFor();
  await page.getByRole("button", { name: "Begleitung speichern" }).click();
  await page.click('#cee-save [data-way="catalog"]');
  await page.fill("#cee-to-name", "Tracks");
  await page.click("#cee-save-go");
  await toast(page, "Begleitung Alte ist in Tracks.");
  await page.click("#cee-tab-sample-ai");
  await describe(page, "tiny click");
  await page.click("#cee-sample-ai-go");
  await fromMenu(page.locator("#cee-sample-ai-new .cee-sound", { hasText: "tiny click" }).first(), "Sound in den Katalog");
  assert.equal(await page.locator("#cee-to-catalog option:checked").textContent(), "Tracks");
  await page.click("#cee-keep-go");
  await toast(page, "tiny click ist in Tracks.");
  await page.click("#cee-tab-sample-catalog");
  await page.getByRole("button", { name: /^Tracks/ }).click();
  await page.locator("#cee-sampleset .cee-sf-row").nth(1).waitFor();
  const names = page.locator("#cee-sampleset .cee-sf-name input");
  assert.deepEqual((await names.evaluateAll(list => list.map(i => i.value))).sort(), ["Begleitung Alte", "tiny click"]);
  assert.deepEqual(page.errors, []);
});

test("consented tool analytics count a split and one four-sample batch without user text", async () => {
  const page = await h.page();
  await aiApp(page, aiStatus({ installed: ["stems-4", "sound-sfx"] }));
  const events = [];
  await page.route("**/app/analytics-config.mjs", route => route.fulfill({
    contentType: "text/javascript",
    body: 'export const ANALYTICS_CONFIG = { enabled: true, projectKey: "phc_test", privacyUrl: "./analytics-privacy.html", policyVersion: "tools-analytics-test", geoipReady: true };',
  }));
  await page.route("https://eu.i.posthog.com/**", route => {
    if (route.request().method() === "POST") events.push(route.request().postDataJSON());
    return route.fulfill({ json: { status: 1 }, headers: { "access-control-allow-origin": "*" } });
  });
  const outcome = feature => page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/")
    && request.method() === "POST" && request.postDataJSON().event === "operation_result"
    && request.postDataJSON().properties.feature === feature);
  await page.goto(`${h.url}#stems`);
  await page.locator("#cee-analytics-consent").waitFor();
  assert.deepEqual(events, []);
  await page.click("#cee-analytics-choice-accept-all");
  const stemResult = outcome("stems");
  await split(page);
  assert.equal((await stemResult).postDataJSON().properties.item_id, "stems-4");
  await page.goto(`${h.url}#sample-ai`);
  await describe(page, "private generator words");
  const batchResult = outcome("sample_generator");
  await page.click("#cee-sample-ai-go");
  await made(page, 4);
  const { properties } = (await batchResult).postDataJSON();
  assert.equal(properties.item_id, "custom");
  assert.equal(properties.count, 4);
  assert.equal(properties.outcome, "success");
  assert.equal(events.filter(e => e.event === "operation_result" && e.properties.feature === "sample_generator").length, 1);
  assert.doesNotMatch(JSON.stringify(events), /private generator words|Mein Track/);
});
