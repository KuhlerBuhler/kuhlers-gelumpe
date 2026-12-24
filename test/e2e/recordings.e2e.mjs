import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { setUp, connectReal } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";
import { takeWav } from "../support/take.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const rows = page => page.locator(".cee-rec-row").evaluateAll(list => list.map(row => [row.querySelector(".ui-row-title").textContent, row.querySelector(".ui-row-meta").textContent]));

/** The page with the simulated Electribe attached, `takes` ({ number: [seconds, channels, busy] }) on its card, the Recordings tab open. */
async function open(takes, query = "card&takes") {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?${query}#device`);
  await page.evaluate(() => window.__ceeStubReady);
  for (const [number, [seconds, channels, busy = false]] of Object.entries(takes)) {
    await page.evaluate(([n, b64, busy]) => window.__ceeTakes.set(n, { bytes: Uint8Array.from(atob(b64), c => c.charCodeAt(0)), busy }), [Number(number), Buffer.from(takeWav(seconds, channels)).toString("base64"), busy]);
  }
  await connectReal(page);
  await page.click("#cee-tab-recordings");
  return page;
}

test("the takes on the Electribe are listed over USB, played and saved; there is no delete button there", async () => {
  const page = await open({ 1: [2, 2], 2: [5, 1], 3: [1, 2, true] });
  await page.click("#cee-rec-device");
  await page.locator(".cee-rec-row").first().waitFor();
  assert.deepEqual(await rows(page), [["REC0003.WAV", "0,2 MB"], ["REC0002.WAV", "0:05 min, Mono, 0,5 MB"], ["REC0001.WAV", "0:02 min, Stereo, 0,4 MB"]]);
  assert.match(await page.locator("[data-take='3']").textContent(), /Wird gerade aufgenommen/);
  assert.equal(await page.locator("[data-take='3'] button").count(), 0);
  assert.equal(await page.locator("[data-action='trash']").count(), 0);
  await page.click("[data-take='1'] [data-action='play']");
  await page.locator("[data-take='1'] audio").waitFor();
  await page.waitForFunction(() => document.querySelector("[data-take='1'] audio").readyState > 0);
  assert.equal(Math.round(await page.locator("[data-take='1'] audio").evaluate(a => a.duration)), 2);
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("[data-take='2'] [data-action='download']")]);
  assert.equal(download.suggestedFilename(), "REC0002.WAV");
  assert.deepEqual(new Uint8Array(await readFile(await download.path())), takeWav(5, 1));
  assert.equal(await page.locator("[data-take='1'] audio").count(), 1, "the player of the other take stays");
  assert.deepEqual(page.errors, []);
});

test("a running read shows its progress and stops on Abbrechen", async () => {
  const page = await open({ 1: [40, 2] }, "card&takes&latency=60");
  await page.click("#cee-rec-device");
  await page.click("[data-take='1'] [data-action='download']");
  await page.waitForFunction(() => /von 7,3 MB, noch etwa \d+:\d\d min/.test(document.querySelector("#cee-rec-job").textContent));
  await page.click("#cee-rec-cancel");
  await page.locator("#cee-rec-job").waitFor({ state: "hidden" });
  await page.locator("#app-toasts .cee-toast", { hasText: "Abgebrochen" }).waitFor();
  assert.equal(await page.locator("[data-take='1'] [data-action='download']").isEnabled(), true);
});

test("an empty card and a firmware from before the recording say what to do", async () => {
  const empty = await open({});
  await empty.click("#cee-rec-device");
  await empty.waitForFunction(() => /SHIFT \+ REC/.test(document.querySelector("#cee-rec-summary").textContent));
  const old = await open({}, "card");
  await old.click("#cee-rec-device");
  await old.locator("#app-toasts .cee-toast", { hasText: "neueste BLECHTRIBE" }).waitFor();
});

test("a card in the computer: takes are listed without a device and deleted only after the question", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#recordings`);
  assert.equal(await page.locator("#cee-rec-device").isDisabled(), true);
  await page.evaluate(async b64 => {
    const root = await (await navigator.storage.getDirectory()).getDirectoryHandle("ES2", { create: true });
    const dir = await root.getDirectoryHandle("Recordings", { create: true });
    for (const name of ["REC0001.WAV", "REC0002.WAV", "notes.txt"]) {
      const out = await (await dir.getFileHandle(name, { create: true })).createWritable();
      await out.write(Uint8Array.from(atob(b64), c => c.charCodeAt(0)));
      await out.close();
    }
    window.showDirectoryPicker = async () => root;
  }, Buffer.from(takeWav(1, 2)).toString("base64"));
  await page.click("#cee-rec-card");
  await page.locator(".cee-rec-row").first().waitFor();
  assert.deepEqual((await rows(page)).map(r => r[0]), ["REC0002.WAV", "REC0001.WAV"]);
  await page.click("[data-take='1'] [data-action='trash']");
  await page.locator("dialog[open]").getByRole("button", { name: "Abbrechen" }).click();
  assert.equal(await page.locator(".cee-rec-row").count(), 2);
  await page.click("[data-take='1'] [data-action='trash']");
  await page.locator("dialog[open]").getByRole("button", { name: "Löschen" }).click();
  await page.locator("[data-take='1']").waitFor({ state: "detached" });
  await page.click("#cee-rec-card");
  await page.waitForFunction(() => document.querySelectorAll(".cee-rec-row").length === 1);
  assert.deepEqual(page.errors, []);
});
