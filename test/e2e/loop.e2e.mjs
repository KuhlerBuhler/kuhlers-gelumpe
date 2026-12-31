import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { stat } from "node:fs/promises";
import { setUp } from "./harness.mjs";
import { severeViolations } from "./support/axe.mjs";
import { file } from "../support/sample-file.mjs";
import { drumTrack, RATE } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

async function open(bpm = 125, seconds = 20) {
  const page = await h.page();
  await page.goto(`${h.url}#loop`);
  assert.equal(await page.locator("#cee-loop-result").isVisible(), false, "the page starts with the upload field alone");
  await page.setInputFiles("#cee-loop-file", h.file("Mein Track.wav", toWav16(drumTrack(bpm, seconds, 1))));
  await page.locator("#cee-loop-result").waitFor();
  return page;
}
const names = page => page.locator(".cee-sf-row .cee-sf-name input").evaluateAll(list => list.map(i => i.value));

test("a track shows its tempo; the saved loop has the picked number of bars", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-nav-title").textContent(), "BPM & Loops");
  assert.ok(Math.abs(Number(await page.inputValue("#cee-loop-bpm")) - 125) < 0.3, await page.inputValue("#cee-loop-bpm"));
  assert.deepEqual(await severeViolations(page), []);
  for (const bars of [4, 1]) {
    await page.locator(`#cee-loop-bars input[value="${bars}"]`).check({ force: true });
    const wav = await h.download(page, () => page.click("#cee-loop-save"));
    const seconds = (wav.length - 44) / 2 / RATE;
    assert.ok(Math.abs(seconds - (bars * 4 * 60) / 125) < 0.02, `${bars} bars: ${seconds} s`);
  }
  await page.click("#cee-loop-play");
  assert.equal(await page.locator("#cee-loop-play").textContent(), "Stopp");
  await page.click("#cee-tab-sampleset");
  assert.equal(await page.locator("#cee-loop-play").textContent(), "Abspielen", "leaving the page ends the playback");
  assert.deepEqual(page.errors, []);
});

test("a new tempo makes the loop shorter or longer at the same pitch and names the file; the track's own tempo takes it back", async () => {
  const page = await open();
  assert.equal(await page.inputValue("#cee-loop-new-bpm"), await page.inputValue("#cee-loop-bpm"), "as the track until it is changed");
  const save = async () => { const [file] = await Promise.all([page.waitForEvent("download"), page.click("#cee-loop-save")]); return { name: file.suggestedFilename(), size: (await stat(await file.path())).size }; };
  const own = await save();
  const enter = async (id, value) => { await page.fill(id, value); await page.press(id, "Enter"); };
  await enter("#cee-loop-new-bpm", "160");
  const fast = await save();
  assert.match(fast.name, /_160\.wav$/);
  assert.ok(Math.abs((fast.size - 44) / (own.size - 44) - 125 / 160) < 0.003, `${fast.size} of ${own.size}`);
  assert.ok(Math.abs(Number(await page.inputValue("#cee-loop-bpm")) - 125) < 0.3, "the track keeps its tempo");
  await enter("#cee-loop-new-bpm", "20");
  assert.equal(await page.inputValue("#cee-loop-new-bpm"), "160.0", "out of range");
  await enter("#cee-loop-new-bpm", await page.inputValue("#cee-loop-bpm"));
  assert.deepEqual(await save(), own);
  assert.deepEqual(page.errors, []);
});

test("a loop goes into the open sample file, or waits for the next one that is opened", async () => {
  const page = await open();
  await page.click("#cee-loop-to-samples");
  await page.locator("#cee-area-sampleset").waitFor();
  await page.locator("#app-toasts .cee-toast", { hasText: "Mein Track_125" }).waitFor();
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file({ 500: "Kick" })));
  await page.locator(".cee-sf-row").nth(1).waitFor();
  assert.deepEqual(await names(page), ["Kick", "Mein Track_125"]);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), false, "the loop is a change to save");
  await page.click("#cee-tab-loop");
  await page.click("#cee-loop-to-samples");
  await page.locator(".cee-sf-row").nth(2).waitFor();
  assert.deepEqual(await names(page), ["Kick", "Mein Track_125", "Mein Track_125"]);
  assert.deepEqual(page.errors, []);
});

test("a file that holds no audio is refused with a toast and the upload field stays", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#loop`);
  assert.equal(await page.locator("#cee-loop-other").isVisible(), false);
  await page.setInputFiles("#cee-loop-file", h.file("bad.wav", new Uint8Array(5000)));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "bad.wav" }).waitFor();
  assert.equal(await page.locator("#cee-loop .ui-dropzone").isVisible(), true);
  assert.equal(await page.locator("#cee-loop-result").isVisible(), false);
  assert.equal(await page.locator("#cee-loop-name").textContent(), "BPM & Loops");
});

test("the track's name is the title, and the button next to it takes another track", async () => {
  const page = await open(125, 10);
  const title = page.locator("#cee-loop h1");
  assert.equal(await title.textContent(), "Mein Track.wav");
  const swapTo = async (name, bytes) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.click("#cee-loop-other")]);
    await chooser.setFiles(h.file(name, bytes));
  };
  await swapTo("bad.wav", new Uint8Array(5000));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "bad.wav" }).waitFor();
  assert.equal(await title.textContent(), "Mein Track.wav", "a file that does not open leaves the track as it was");
  assert.equal(await page.locator("#cee-loop-result").isVisible(), true);
  await swapTo("Zweiter.wav", toWav16(drumTrack(100, 10, 1)));
  await page.locator("#cee-loop-result").waitFor();
  assert.equal(await title.textContent(), "Zweiter.wav");
  assert.ok(Math.abs(Number(await page.inputValue("#cee-loop-bpm")) - 100) < 0.3);
  assert.deepEqual(page.errors, []);
});
