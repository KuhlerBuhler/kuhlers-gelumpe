/** Stem Extractor and Sample AI with the app's side played by support/ai-app.mjs: no model is loaded and none runs. */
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
  await page.locator(`#cee-area-${hash} h1`).first().waitFor();
  return page;
}
const asked = (page, command) => page.evaluate(name => window.__ai.asked.filter(([c]) => c === name).map(([, args]) => args), command);
const toast = (page, text) => page.locator("#app-toasts .cee-toast", { hasText: text }).waitFor();
const song = () => h.file("Mein Track.wav", toWav16(drumTrack(125, 8, 1)));
const wavShape = bytes => { const v = new DataView(bytes.buffer, bytes.byteOffset); return { channels: v.getUint16(22, true), seconds: v.getUint32(40, true) / v.getUint32(28, true) }; };

test("the phone lists both pages, splits a song and makes a sample", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => { window.__GELUMPE_MOBILE = { version: "0.0.0", platform: "android" }; });
  await aiApp(page, aiStatus({ ram: 12, engine: "litert-app", installed: ["stems-4", "sound-sfx"] }));
  await page.goto(`${h.url}#stems`);
  await page.setInputFiles("#cee-stems-file", song());
  await page.locator("#cee-stems-play:enabled").waitFor();
  assert.equal(await page.locator("#cee-tab-stems").count(), 1);
  await page.goto(`${h.url}#sample-ai`);
  await page.locator("#cee-ai-model-sound-sfx").waitFor({ state: "attached" });
  assert.equal(await page.locator("#cee-ai-model-sound-music, #cee-ai-model-sound-medium").count(), 0);
  await page.fill("#cee-sample-ai-prompt", "short kick");
  await page.click("#cee-sample-ai-go");
  await page.locator("#cee-sample-ai-new .cee-sample-ai-sound").waitFor();
  await page.goto(`${h.url}#baukasten`);
  await page.locator("#cee-studio-card-stems").waitFor();
  await page.locator("#cee-studio-card-sample-ai").waitFor();
});

test("the website lists neither page", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#stems`);
  await page.locator("#cee-tab-loop").waitFor();
  assert.equal(await page.locator("#cee-tab-stems, #cee-tab-sample-ai").count(), 0);
  await page.goto(`${h.url}#baukasten`);
  await page.locator("#cee-studio-card-tools").waitFor();
  assert.equal(await page.locator("#cee-studio-card-stems, #cee-studio-card-sample-ai").count(), 0);
});

test("the computer is named, the model that fits is recommended, and a load can be stopped, gone on with and deleted", async () => {
  const page = await open("stems", { ram: 32, free: 50 });
  await page.locator("#cee-stems-computer", { hasText: "Apple M4 mit 32 GB Arbeitsspeicher, macOS 27.0, 50 GB frei" }).waitFor();
  await page.locator("#cee-ai-model-stems-4", { hasText: "Passt am besten." }).waitFor();
  assert.equal(await page.locator("#cee-stems-work").isVisible(), false, "without a model there is nothing to drop a song on");
  assert.deepEqual(await severeViolations(page), []);
  await page.evaluate(() => { window.__ai.hold = true; });
  await page.click("#cee-ai-get-stems-4");
  await page.locator("#cee-ai-model-stems-4 .ui-progress").waitFor();
  assert.equal(await page.locator("#cee-ai-get-stems-2").isDisabled(), true, "one load at a time");
  await page.evaluate(() => { window.__ai.status.install.done = window.__ai.status.install.total / 2; });
  await page.click("#cee-ai-stop-stems-4");
  await page.locator("#cee-ai-get-stems-4", { hasText: "Weiter laden" }).waitFor();
  await page.evaluate(() => { window.__ai.hold = false; });
  await page.click("#cee-ai-get-stems-4");
  await toast(page, "4 Spuren ist bereit.");
  await page.locator("#cee-stems-work").waitFor();
  assert.equal(await page.locator("#cee-stems-model-panel").evaluate(d => d.open), false, "the models fold away once one is there");
  await page.locator("#cee-stems-model-panel summary").click();
  await page.click("#cee-ai-drop-stems-4");
  await page.getByRole("dialog").getByRole("button", { name: "Löschen" }).click();
  await page.locator("#cee-ai-get-stems-4").waitFor();
  assert.deepEqual(await asked(page, "ai_remove"), [{ model: "stems-4" }]);
  assert.deepEqual(page.errors, []);
});

test("a load that fails says why", async () => {
  const page = await open("stems", {});
  await page.evaluate(() => { window.__ai.fail = "network"; });
  await page.click("#cee-ai-get-stems-2");
  await toast(page, "Die Verbindung ist abgebrochen.");
  await page.locator("#cee-ai-get-stems-2", { hasText: "Weiter laden" }).waitFor();
});

test("a weak computer is told what is too large for it", async () => {
  const page = await open("sample-ai", { ram: 8, engine: "litert" });
  await page.locator("#cee-ai-model-sound-medium", { hasText: "braucht 16 GB Arbeitsspeicher, hier sind es 8 GB" }).waitFor();
  assert.equal(await page.locator("#cee-ai-get-sound-medium").isDisabled(), true);
  await page.locator("#cee-ai-model-sound-sfx", { hasText: "Passt am besten" }).waitFor();
});

test("a song is split, opens on the mixer, and its tracks and the mix are saved", async () => {
  const page = await open("stems", { installed: ["stems-4"] });
  await page.setInputFiles("#cee-stems-file", song());
  await page.locator("#cee-stems-song").waitFor();
  assert.equal(await page.locator("#cee-stems-title").textContent(), "Mein Track");
  assert.match(await page.locator("#cee-stems-song .muted").first().textContent(), /12[45] BPM/);
  const [{ order }] = await asked(page, "ai_start");
  assert.equal(order.model, "stems-4");
  const sent = await page.evaluate(() => window.__ai.song) / 4;
  assert.ok(Math.abs(sent - 8 * 44100) < 10, `the whole song goes over as 16 bit stereo at 44100 Hz: ${sent} frames`);
  assert.deepEqual(await page.locator(".cee-stems-name").allTextContents(), ["Gesang", "Schlagzeug", "Bass", "Rest"]);
  await page.locator("#cee-stems-play:enabled").waitFor();
  assert.deepEqual(await severeViolations(page), []);
  const one = await h.download(page, () => page.getByRole("button", { name: "Bass als WAV speichern" }).click());
  assert.deepEqual(wavShape(one), { channels: 2, seconds: 1 });
  // The toast about the saved track stands beside the button for the mix, not over it, in the smallest window too.
  const wide = page.viewportSize();
  await page.setViewportSize({ width: 900, height: 600 });
  await page.click("#cee-stems-save", { trial: true, timeout: 2000 });
  await page.setViewportSize(wide);
  const mix = await h.download(page, () => page.click("#cee-stems-save"));
  assert.equal(wavShape(mix).channels, 2);
  await page.click("#cee-stems-play");
  await page.locator("#cee-stems-play[title=Pause]").waitFor();
  await page.click("#cee-tab-loop");
  await page.click("#cee-tab-stems");
  await page.locator("#cee-stems-play[title=Abspielen]").waitFor();
  for (const mute of await page.locator(".cee-stems-channel button").all()) await mute.click();
  await page.click("#cee-stems-save");
  await toast(page, "Alle Spuren sind stumm.");
  assert.deepEqual(page.errors, []);
});

test("a track goes on to BPM & Loops, a song leaves the list when it is deleted", async () => {
  const page = await open("stems", { installed: ["stems-2"] }, { stems: [{ id: "1", title: "Alter Song", model: "stems-2", created: 1.7e12, took: 9000, seconds: 6, bpm: 97.4, bytes: 2e6, stems: ["vocals", "accompaniment"] }] });
  await page.locator(".cee-stems-open", { hasText: "Alter Song" }).click();
  await page.locator("#cee-stems-play:enabled").waitFor();
  await page.getByRole("button", { name: "Loop aus Begleitung schneiden" }).click();
  await page.locator("#cee-loop-result").waitFor();
  assert.match(await page.locator("#cee-loop-name").textContent(), /^Alter Song Begleitung/);
  assert.equal(await page.locator("#cee-loop-bpm").inputValue(), "97.4");
  await page.click("#cee-tab-stems");
  await page.click("#cee-stems-new");
  await page.getByRole("button", { name: "Alter Song löschen" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Löschen" }).click();
  await page.locator("#cee-stems-past").waitFor({ state: "hidden" });
});

test("a sound model asks for its licence once, and the page names Stability AI", async () => {
  const page = await open("sample-ai", {});
  await page.locator("#cee-ai-credit", { hasText: "Powered by Stability AI" }).waitFor();
  await page.click("#cee-ai-get-sound-sfx");
  await page.getByRole("dialog").getByRole("button", { name: "Abbrechen" }).click();
  assert.deepEqual(await asked(page, "ai_install"), []);
  await page.click("#cee-ai-get-sound-sfx");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-ai-agree");
  await toast(page, "Effekte ist bereit.");
  await page.locator("#cee-samples-model-panel summary").click();
  await page.click("#cee-ai-get-sound-music");
  await toast(page, "Musik ist bereit.");
  assert.equal(await page.locator("#cee-ai-licence").count(), 0);
});

test("a description becomes a sound to hear, save and hand to the samples", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] });
  await page.click("#cee-sample-ai-go");
  await page.getByText("Beschreib, was zu hören sein soll.").waitFor();
  await page.fill("#cee-sample-ai-prompt", "tiny click");
  await page.locator("#cee-sample-ai-seconds").fill("2");
  await page.click("#cee-sample-ai-go");
  const sound = page.locator("#cee-sample-ai-new .cee-sample-ai-sound", { hasText: "tiny click" });
  await sound.waitFor();
  const [{ order }] = await asked(page, "ai_start");
  assert.deepEqual([order.model, order.title, order.seconds, Number.isInteger(order.seed)], ["sound-sfx", "tiny click", 2, true]);
  await sound.locator(".ui-player-toggle").click();
  await sound.locator(".ui-player-toggle[title=Pause]").waitFor();
  assert.deepEqual(await severeViolations(page), []);
  const wav = await h.download(page, () => sound.getByRole("button", { name: "Als WAV speichern" }).click());
  assert.equal(wavShape(wav).seconds, 2);
  await sound.getByRole("button", { name: "Zu den Samples" }).click();
  await page.locator("#cee-area-sampleset").waitFor();
  await toast(page, "dann kommt tiny click dazu");
  assert.deepEqual(page.errors, []);
});

test("clicking on in one place deletes one sound after the other, each with a second click", async () => {
  const sounds = Array.from({ length: 12 }, (_, i) => ({ id: String(1700000000100 - i), title: i % 3 ? `hit ${i}` : `a long description of a metallic hit in an empty hall with a slow tail and some noise, number ${i}`, model: "sound-sfx", created: 1700000000100 - i, took: 1100, seconds: 1, bytes: 176444, seed: i }));
  const page = await open("sample-ai", { installed: ["sound-sfx"] }, { samples: sounds });
  const cards = page.locator("#cee-sample-ai-list .cee-sample-ai-sound");
  const trash = card => card.getByRole("button", { name: "Sound löschen", exact: true });
  const tick = page.getByRole("button", { name: "Sound wirklich löschen" });
  assert.equal(await cards.count(), 5, "a history shows five at first");
  await page.getByRole("button", { name: "Weitere laden (7)" }).click();
  await page.getByRole("button", { name: "Weitere laden (2)" }).click();
  await page.getByRole("button", { name: "Weitere laden" }).waitFor({ state: "hidden" });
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
  await page.evaluate(() => { for (let n = document.querySelector("#cee-sample-ai-list"); n; n = n.parentElement) n.scrollTop = n.scrollHeight; });
  await trash(cards.nth(8)).scrollIntoViewIfNeeded();
  const box = await trash(cards.nth(8)).boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let i = 0; i < 10; i++) { await page.mouse.down(); await page.mouse.up(); }
  assert.equal(await cards.count(), 8);
  assert.deepEqual((await asked(page, "ai_result_remove")).map(({ id }) => id), sounds.slice(8).map(({ id }) => id));
  assert.equal(await page.locator("dialog[open]").count(), 0);

  await trash(cards.nth(0)).focus();
  for (let i = 0; i < 16; i++) await page.keyboard.press("Enter");
  await cards.first().waitFor({ state: "detached" });
  assert.equal(await page.evaluate(() => document.activeElement.id), "cee-sample-ai-prompt");
  assert.deepEqual(page.errors, []);
});

test("a sound the app could not delete comes back", async () => {
  const page = await open("sample-ai", { installed: ["sound-sfx"] }, { samples: [{ id: "1700000000100", title: "hit", model: "sound-sfx", created: 1700000000100, took: 1100, seconds: 1, bytes: 176444, seed: 1 }] });
  await page.evaluate(() => {
    const { invoke } = window.__TAURI__.core;
    window.__TAURI__.core.invoke = async (command, ...rest) => { if (command === "ai_result_remove") throw "failed"; return invoke(command, ...rest); };
  });
  const sound = page.locator("#cee-sample-ai-list .cee-sample-ai-sound", { hasText: "hit" });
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
  await page.fill("#cee-sample-ai-prompt", "tiny click");
  await page.locator("#cee-sample-ai-seconds").fill("1");
  await page.click("#cee-sample-ai-go");
  const sound = page.locator("#cee-sample-ai-new .cee-sample-ai-sound", { hasText: "tiny click" });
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
  await page.fill("#cee-sample-ai-prompt", "x");
  await page.click("#cee-sample-ai-go");
  await toast(page, "Der Arbeitsspeicher hat nicht gereicht.");
  await page.locator("#cee-sample-ai-go:enabled").waitFor();
  assert.equal(await page.locator("#cee-sample-ai-job").isVisible(), false);
});
