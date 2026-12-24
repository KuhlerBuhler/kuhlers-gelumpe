import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp, pickModel } from "./harness.mjs";
import { tempDir } from "../support/lifetime.mjs";
import { fakeService, fakeEsxService, TOKEN, ESX_TOKEN } from "./support/fake-emu.mjs";
import { makeEsxPart, makeZip } from "../helpers.mjs";
import { sha256, esxPart } from "../../src/firmware.mjs";
import { applyPatches } from "../../src/patch.mjs";
import { ESX_SHA256, KORG_DOWNLOADS } from "../../src/patcher.mjs";

// The Patcher's way for the ESX-1 (site/app/patcher-esx.mjs), against stand-ins of both services (fake-emu.mjs). The
// files are made up (test/helpers.mjs): the page is told the made-up .BSS is Korg's OS 1.02 (the page's ESX_SHA256 is
// swapped). BLECH-ESX (data/patches/blech-esx.json) is not there before its first patches: the page gets a 404 for it,
// whatever the repository holds, or a set of the made-up patches here. The folders the services would use are throwaway
// ones: nothing here may touch ~/.gelumpe.
const SD_DIR = tempDir("cee-e2e-sd-");
const SM_DIR = tempDir("cee-e2e-sm-");
process.env.GELUMPE_SD_DIR = SD_DIR;
process.env.GELUMPE_SM_DIR = SM_DIR;
process.env.GELUMPE_NAND_DIR = tempDir("cee-e2e-nand-");
let h;
let e2;
let esx;
let korg;
const served = {};

// Of different sizes, so their order in an upload shows; the .BSS is the OS's 2 MiB.
const FILES = { BFS: makeEsxPart("BFS", { size: 512 }), BSS: makeEsxPart("BSS", { size: 0x200000 }), BDS: makeEsxPart("BDS", { size: 768 }) };
const UPLOAD = 512 + 0x200000 + 768;
const AT = 0x150000;                           // a change of the .BSS (file offset), as in test/patch.test.mjs
const upload = (bss = FILES.BSS) => new Uint8Array([...FILES.BFS, ...bss, ...FILES.BDS]);

before(async () => {
  h = await setUp(() => [], { emu: served });
  e2 = await fakeService(new URL(h.url).origin, { sdDir: SD_DIR });
  esx = await fakeEsxService(new URL(h.url).origin, { smDir: SM_DIR });
  Object.assign(served, { port: e2.port, token: TOKEN, esx: { port: esx.port, token: ESX_TOKEN } });
  korg = await sha256(FILES.BSS);
});
after(async () => {
  for (const fake of [e2, esx]) { fake.server.closeAllConnections?.(); fake.server.close(); }
  await h.tearDown();
});

const CODE = [0x00, 0x09, 0x00, 0x0b];

/** An own patch in JSON: four bytes of code with a start-phase exception, no word sum of its own (applyPatches sets it). */
async function ownPatch({ id = "esx-test", name = "ESX-Test", at = AT } = {}) {
  return {
    format: "gelumpe-patch", version: 1, id, name, builds: ["esx"],
    changes: [{ file: at, bytes: "0009000b", expect: await sha256(FILES.BSS.subarray(at, at + 4)) }],
    startPhase: [{ file: at, length: 4, why: "test" }],
  };
}
/** A made-up kill switch (data/patches/kill-switch-esx.json): the id of the real one, the four bytes of ownPatch. */
const killSwitch = () => ownPatch({ id: "kill-switch", name: "Notschalter" });
/** BLECH-ESX of made-up patches, as esxWay serves it: the set and its patch files. */
const blechEsx = patches => ({
  set: { format: "gelumpe-patch-set", version: 1, id: "blech-esx", name: "BLECH-ESX", patches: patches.map(p => `data/patches/${p.id}.json`) },
  files: Object.fromEntries(patches.map(p => [`data/patches/${p.id}.json`, p])),
});

const ipsRecord = (at, bytes) => [at >> 16, (at >> 8) & 0xff, at & 0xff, bytes.length >> 8, bytes.length & 0xff, ...bytes];
const ips = (...records) => Uint8Array.from([...Buffer.from("PATCH"), ...records.flat(), ...Buffer.from("EOF")]);
/** An IPS patch that changes the same four bytes and nothing else: the word sum of the .BSS is no longer 0. */
function brokenIps() {
  return ips(ipsRecord(AT, CODE));
}
/** The same four bytes, and a word 0x100 further on that takes their difference back: the word sum stays 0. */
function keptIps() {
  const view = new DataView(FILES.BSS.buffer);
  const back = (view.getUint32(AT + 0x100) - (0x0009000b - view.getUint32(AT))) >>> 0;
  return ips(ipsRecord(AT, CODE), ipsRecord(AT + 0x100, [back >>> 24, (back >> 16) & 0xff, (back >> 8) & 0xff, back & 0xff]));
}

const json = body => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

/**
 * The Patcher page with the ESX-1 chosen in the wizard, at its goal page. The page asks for BLECH-ESX: a 404, `delayMs`
 * late, or `set` (blechEsx). `verified` stands in for data/patches/verified.json, `kill` for the kill switch's file.
 */
async function esxWay({ set = null, delayMs = 0, verified = null, kill = null, init = null } = {}) {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  esx.seen.check = null;
  esx.seen.system = null;
  esx.seen.start = null;
  const page = await h.page();
  if (init) await page.addInitScript(init.script, init.args);
  page.missing = [];
  page.noSet = !set;
  page.on("response", r => { if (r.status() === 404) page.missing.push(new URL(r.url()).pathname); });
  // The real hash is that of Korg's file; the page gets the made-up one's.
  await page.route(/\/src\/patcher\.mjs$/, async route => {
    const res = await route.fetch();
    await route.fulfill({ response: res, body: (await res.text()).replace(ESX_SHA256, korg) });
  });
  await page.route(/\/data\/patches\/blech-esx\.json$/, async route => {
    await new Promise(r => setTimeout(r, delayMs));
    await route.fulfill(set ? json(set.set) : { status: 404, body: "" });
  });
  for (const [url, patch] of Object.entries(set?.files ?? {})) await page.route(new RegExp(`/${url.replaceAll(".", "\\.")}$`), route => route.fulfill(json(patch)));
  if (verified) await page.route(/\/data\/patches\/verified\.json$/, route => route.fulfill(json(verified)));
  if (kill) await page.route(/\/data\/patches\/kill-switch-esx\.json$/, route => route.fulfill(json(kill)));
  await page.goto(`${h.url}#emu=${e2.port}:${TOKEN}&esx=${esx.port}:${ESX_TOKEN}`);
  await page.click("#cee-tab-patcher");
  await page.locator(".cee-patch-title").waitFor();
  await page.click("#cee-patch-wiz-esx");
  await page.click("#cee-patch-next");
  await page.locator("#cee-patch-esx-goal:not([hidden])").waitFor();
  return page;
}

/** The goal `id` chosen, at step 1 with the field for the user's own files, or with Korg's firmware as it is chosen first. */
async function goal(page, id, { source = "own" } = {}) {
  await page.click(`#cee-patch-esx-goal-${id}`);
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-1:not([hidden])").waitFor();
  if (source === "own") await page.click("#cee-patch-esx-source-own");
}

/** Korg's zip as its server sends it: the three files in a folder, beside a PDF and macOS copies. */
const korgZip = (files = FILES) => makeZip([
  { name: "__MACOSX/ESX_V102/._ESX0102N.BSS", bytes: Uint8Array.of(1) },
  { name: "ESX_V102/ESX_102_HowTo.pdf", bytes: Uint8Array.of(9) },
  ...Object.entries(files).map(([kind, bytes]) => ({ name: `ESX_V102/ESX0102.${kind}`, bytes, method: 8 })),
]);

const drop = (page, files) => page.setInputFiles("#cee-patch-esx-file", Object.entries(files).map(([kind, bytes]) => h.file(`ESX0102.${kind}`, bytes)));

/** The three files dropped (in another order than BFS, BSS, BDS): the page stands at step 2, the patch. */
async function atPatch(page) {
  await goal(page, "blech");
  await drop(page, { BDS: FILES.BDS, BSS: FILES.BSS, BFS: FILES.BFS });
  await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled);
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-2:not([hidden])").waitFor();
}

/** The three files dropped and the own patch taken: the page stands at step 3. */
async function atTest(page, patch) {
  await atPatch(page);
  await page.setInputFiles("#cee-patch-esx-blech-file", h.file("own.patch", patch));
  await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled);
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-3:not([hidden])").waitFor();
}

/** The check of step 3 run, and over: passed, the way goes on, or not, the run can be tried again. */
async function runCheck(page) {
  await page.click("#cee-patch-esx-run");
  await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled || !document.querySelector("#cee-patch-esx-run").disabled);
}

/**
 * The page's errors, but for the one a browser logs for the missing set: BLECH-ESX is not there before its first patches
 * (src/patcher.mjs, ESX_SET_URL), and the page asks for it once.
 */
function errors(page) {
  assert.deepEqual(page.missing, page.noSet ? ["/data/patches/blech-esx.json"] : [], "only the set is missing, asked for once");
  return page.errors.filter(e => !/status of 404/.test(e));
}

/** Toasts that stay lie over the buttons: closed, as the user would. */
async function closeToasts(page) {
  const open = page.locator("#app-toasts .cee-toast:not([data-closing]) .cee-toast-close");
  while (await open.count()) await open.first().click();
}

test("patcher-esx: the wizard's fifth card is the ESX-1, its way has its own two goals, and Zurück goes back to the wizard", async () => {
  const page = await esxWay();
  assert.equal(await page.locator("#cee-patch-wiz-esx").getAttribute("data-device"), "esx");
  assert.equal(await page.locator("#cee-patch-nav").isVisible(), false, "the Electribe 2's way is away");
  assert.equal(await page.locator("#cee-area-patcher h1").count(), 1, "one title for both ways");
  assert.deepEqual(await page.locator("#cee-patch-esx-goals [role=radio]").evaluateAll(l => l.map(b => b.id)), ["cee-patch-esx-goal-blech", "cee-patch-esx-goal-original"]);
  assert.match(await page.locator("#cee-patch-esx-goal-blech").textContent(), /^BLECH-ESX/);
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), true, "a goal first");
  assert.equal(await page.locator("#cee-patch-esx-way").isVisible(), false, "the way comes after the goal");
  const [nav, back] = await Promise.all(["#cee-patch-esx-nav", "#cee-patch-esx-back"].map(id => page.locator(id).boundingBox()));
  assert.equal(back.x, nav.x, "Zurück at the left of the row, as on the Electribe 2's way");
  await page.click("#cee-patch-esx-back");
  await page.locator("#cee-patch-wiz-devices").waitFor();
  assert.equal(await page.locator("#cee-patch-esx").isVisible(), false);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: the three files, an own patch with the word sum 0, the quick check on the ESX-1's service with its progress, SYSTEM.BSS and the guide", async () => {
  const page = await esxWay();
  await goal(page, "blech");
  // two files are not the firmware: the page names the one missing
  await drop(page, { BFS: FILES.BFS, BSS: FILES.BSS });
  await page.locator("#app-toasts .cee-toast.err", { hasText: "fehlt .BDS" }).waitFor();
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), true);
  await closeToasts(page);
  await drop(page, { BDS: FILES.BDS, BSS: FILES.BSS, BFS: FILES.BFS });
  await page.locator("#cee-patch-esx-file-info", { hasText: "Korgs OS 1.02 der ESX-1" }).waitFor();
  await page.click("#cee-patch-esx-next");

  // step 2: no BLECH-ESX yet, so no "Neuste Version"; the own patch
  await page.locator("#cee-patch-esx-step-2:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-patch-esx-patch-latest").isVisible(), false, "no set, no latest version");
  assert.equal(await page.locator("#cee-patch-esx-no-set").isVisible(), true);
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), true, "a patch first");
  await page.setInputFiles("#cee-patch-esx-blech-file", h.file("own.patch", JSON.stringify(await ownPatch())));
  await page.locator("#cee-patch-esx-plan li", { hasText: "ESX-Test" }).waitFor();
  // the arrow keys move between the cards there are: without a set the own patch stays chosen
  await page.focus("#cee-patch-esx-patch-own");
  await page.keyboard.press("ArrowDown");
  assert.equal(await page.getAttribute("#cee-patch-esx-patch-own", "aria-checked"), "true");
  assert.equal(await page.getAttribute("#cee-patch-esx-patch-own", "tabindex"), "0", "Tab still lands on it");
  assert.equal(await page.locator("#cee-patch-esx-plan li", { hasText: "ESX-Test" }).count(), 1);
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), false);
  await page.click("#cee-patch-esx-next");

  // step 3: the quick test is the default; the check runs on the ESX-1's service and shows its progress
  await page.locator("#cee-patch-esx-step-3:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-patch-esx-test input[value=quick]").isChecked(), true);
  esx.hooks.checkDelayMs = 3000;
  esx.hooks.checkProgress = { state: "running", total: 10, done: 4, ok: 4, fail: 0, groups: [
    { id: "bootmap", name: "Start", total: 6, done: 4, state: "running", ok: 4, fail: 0 },
    { id: "dsp_cases", name: "DSP", total: 4, done: 0, state: "waiting", ok: 0, fail: 0 }] };
  const e2Checks = e2.seen.check;
  try {
    await page.click("#cee-patch-esx-run");
    await page.locator("#cee-patch-esx-groups li", { hasText: "Start" }).waitFor();
    assert.match(await page.locator("#cee-patch-esx-note").textContent(), /^4 von 10, \d+:\d\d$/);
    assert.equal(await page.locator("#cee-patch-esx-bar").getAttribute("aria-valuenow"), "40");
    await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled);
  } finally {
    esx.hooks.checkDelayMs = 0;
    esx.hooks.checkProgress = { state: "idle" };
  }
  await page.locator("#app-toasts .cee-toast", { hasText: "Im Emulator bestanden." }).waitFor();
  assert.equal(e2.seen.check, e2Checks, "nothing went to the Electribe 2's service");
  const { length, allow, allowCode, quick, foreign, pair } = esx.seen.check;
  assert.equal(length, 2 * UPLOAD, "the original upload and the copy's, one after the other");
  assert.deepEqual(new Uint8Array(pair.subarray(0, UPLOAD)), upload(), "the original: BFS, BSS, BDS as taken");
  const copy = new Uint8Array(pair.subarray(UPLOAD + 512, UPLOAD + 512 + 0x200000));
  assert.deepEqual(new Uint8Array(pair.subarray(UPLOAD)), upload(copy), "the copy: only the .BSS differs");
  assert.deepEqual([...copy.subarray(AT, AT + 4)], [0x00, 0x09, 0x00, 0x0b]);
  assert.equal(esxPart(copy).sumOk, true, "the compensation word keeps the word sum at 0");
  assert.deepEqual([allow, allowCode, quick, foreign], [null, "0x150000:4", "1", null], "the start-phase exception as an offset of the .BSS; no fields");
  await page.click("#cee-patch-esx-details-title");
  assert.match(await page.locator("#cee-patch-esx-checks").textContent(), /Kopf und Wortsumme der \.BSS.*Start bis zur Hauptschleife.*Notschalter \(STOP\/CANCEL beim Einschalten\).*Kurzprüfung/s);
  // as on the Electribe 2, a copy that passed is not checked again: the full test runs on a patch taken anew
  await page.check("#cee-patch-esx-test input[value=full]", { force: true });
  assert.equal(await page.isDisabled("#cee-patch-esx-run"), true);
  assert.equal(await page.locator("#cee-patch-esx-run").textContent(), "Noch einmal patchen und prüfen");

  // step 4: SYSTEM.BSS of 2 MiB for the root of the card, no card finder; the guide after the download
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-4:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-patch-esx-path").textContent(), "SYSTEM.BSS");
  assert.match(await page.locator("#cee-patch-esx-target").textContent(), /Hauptordner der SmartMedia-Karte, als einzige \.BSS/);
  assert.equal(await page.locator("#cee-patch-esx-download").textContent(), "OS herunterladen (SYSTEM.BSS)");
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("#cee-patch-esx-download")]);
  assert.equal(download.suggestedFilename(), "SYSTEM.BSS");
  const saved = new Uint8Array(readFileSync(await download.path()));
  assert.equal(saved.length, 0x200000);
  assert.deepEqual(saved, copy, "the checked copy");
  const done = page.locator("#cee-patch-esx-done");
  await done.waitFor();
  assert.match(await page.locator("#cee-patch-esx-guide-bss").textContent(), /SYSTEM\.BSS in den Hauptordner der SmartMedia-Karte.*keine andere \.BSS/);
  assert.match(await page.locator("#cee-patch-esx-guide-verup").textContent(), /PATTERN und STEP EDIT.*„ND VerUp“.*„Complete UpDate“ und „Turn OFF Please“/);
  assert.match(await page.locator("#cee-patch-esx-guide-error").textContent(), /„FileLdEr IPLMod“.*„SMInitEr IPLMod“/);
  assert.equal(await page.locator("#cee-patch-esx-exit").count(), 0, "no way out by STOP/CANCEL without the kill switch in the copy");
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: the test is a choice as on the Electribe 2; no test needs the consent and goes straight to step 4, full runs the whole check", async () => {
  const page = await esxWay();
  await atTest(page, JSON.stringify(await ownPatch()));
  assert.equal(await page.locator("#cee-patch-esx-test input:checked").getAttribute("value"), "quick", "the quick test is the default");
  assert.equal(await page.locator("#cee-patch-esx-run").textContent(), "Patchen und testen");
  await page.check("#cee-patch-esx-test input[value=none]", { force: true });
  assert.equal(await page.isDisabled("#cee-patch-esx-run"), true, "not without the consent");
  await page.check("#cee-patch-esx-consent");
  assert.equal(await page.locator("#cee-patch-esx-run").textContent(), "Patchen");
  await page.click("#cee-patch-esx-run");
  await page.locator("#cee-patch-esx-step-4:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-patch-esx-untested").isVisible(), true);
  assert.equal(esx.seen.check, null, "nothing ran in the emulator");

  await page.click("#cee-patch-esx-back");
  assert.equal(await page.isVisible("#cee-patch-esx-test"), true, "back from the end is the test again, ready to run once more");
  await page.check("#cee-patch-esx-test input[value=full]", { force: true });
  await runCheck(page);
  assert.equal(esx.seen.check.quick, null, "the full test asks the ESX-1's service for every check");
  assert.equal(esx.seen.check.allowCode, "0x150000:4");
  // a copy that passed is not checked again, as on the Electribe 2: only a new patch or new files run anew
  assert.equal(await page.isDisabled("#cee-patch-esx-run"), true);
  assert.equal(await page.locator("#cee-patch-esx-run").textContent(), "Noch einmal patchen und prüfen");
  await page.click("#cee-patch-esx-next");
  assert.equal(await page.isVisible("#cee-patch-esx-untested"), false, "a tested copy says nothing of that");
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: a failed check leaves no download and names the ESX-1's check that failed", async () => {
  const page = await esxWay();
  await atTest(page, JSON.stringify(await ownPatch()));
  esx.hooks.checkOk = false;
  try {
    await runCheck(page);
  } finally {
    esx.hooks.checkOk = true;
  }
  await page.locator("#app-toasts .cee-toast.err", { hasText: "Notschalter (STOP/CANCEL beim Einschalten)" }).waitFor();
  assert.equal(await page.locator("#cee-patch-esx-result").isVisible(), false, "nothing to save");
  assert.equal(await page.locator("#cee-patch-esx-done").isVisible(), false);
  assert.equal(await page.locator("#cee-patch-esx-bar").isVisible(), false);
  assert.equal(await page.locator("#cee-patch-esx-next").isVisible(), false, "no step 4");
  assert.equal(await page.locator("#cee-patch-esx-run").textContent(), "Noch einmal patchen und prüfen");
  assert.deepEqual(await page.locator("#cee-patch-esx-way li").evaluateAll(l => l.map(li => li.dataset.state)), ["done", "done", "error", "todo"]);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: with BLECH-ESX loaded, Neuste Version is the default; a .BSS that carries it is patched already, one with some of it partly", async () => {
  const first = await ownPatch();
  const second = await ownPatch({ id: "esx-zwei", name: "ESX-Zwei", at: AT + 0x100 });
  const page = await esxWay({ set: blechEsx([first, second]) });
  await atPatch(page);
  assert.equal(await page.getAttribute("#cee-patch-esx-patch-latest", "aria-checked"), "true");
  assert.equal(await page.locator("#cee-patch-esx-no-set").isVisible(), false);
  assert.equal(await page.locator("#cee-patch-esx-blech-drop").isVisible(), false, "no field for an own patch");
  assert.deepEqual(await page.locator("#cee-patch-esx-plan li").allTextContents(), ["ESX-Test", "ESX-Zwei"]);
  await page.click("#cee-patch-esx-next");
  await runCheck(page);
  assert.equal(esx.seen.check.allowCode, "0x150000:4,0x150100:4", "the start-phase exceptions of the set's patches");
  assert.equal(esx.seen.check.foreign, null, "the set is ours");

  await page.click("#cee-patch-esx-back");
  await page.click("#cee-patch-esx-back");
  const both = (await applyPatches(FILES.BSS, [first, second])).bytes;
  await drop(page, { ...FILES, BSS: both });
  await page.locator("#cee-patch-esx-verdict", { hasText: "Schon gepatcht" }).waitFor({ state: "attached" });
  assert.match(await page.locator("#cee-patch-esx-verdict").textContent(), /\(ESX-Test, ESX-Zwei\)/);
  await closeToasts(page);
  const one = (await applyPatches(FILES.BSS, [first])).bytes;
  await drop(page, { ...FILES, BSS: one });
  await page.locator("#cee-patch-esx-verdict", { hasText: "Teils gepatcht" }).waitFor({ state: "attached" });
  assert.match(await page.locator("#cee-patch-esx-verdict").textContent(), /\(ESX-Test\)/);
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), true, "patched already, not again");
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: a copy in verified.json needs no run of the quick check", async () => {
  const patch = await ownPatch();
  const copy = (await applyPatches(FILES.BSS, [patch])).bytes;
  const verified = { format: "gelumpe-verified", version: 1, results: [{ input: await sha256(upload()), output: await sha256(upload(copy)), set: "blech-esx", checks: 23, date: "2026-12-06" }] };
  const page = await esxWay({ verified });
  await atTest(page, JSON.stringify(patch));
  await runCheck(page);
  assert.equal(esx.seen.check, null, "nothing went to the ESX-1's service");
  await page.click("#cee-patch-esx-details-title");
  assert.match(await page.locator("#cee-patch-esx-checks").textContent(), /Schon geprüft/);
  await page.click("#cee-patch-esx-next");
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("#cee-patch-esx-download")]);
  assert.deepEqual(new Uint8Array(readFileSync(await download.path())), copy);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: an IPS patch that keeps the word sum is checked as a foreign one, and a copy with the kill switch gets STOP/CANCEL in the guide", async () => {
  const page = await esxWay({ kill: await killSwitch() });
  await atTest(page, keptIps());
  await runCheck(page);
  assert.equal(esx.seen.check.foreign, "1", "not our patch: no start-phase check");
  assert.equal(esx.seen.check.allowCode, null);
  await page.click("#cee-patch-esx-next");
  await Promise.all([page.waitForEvent("download"), page.click("#cee-patch-esx-download")]);
  await page.locator("#cee-patch-esx-done").waitFor();
  assert.match(await page.locator("#cee-patch-esx-exit").textContent(), /Halte STOP\/CANCEL beim Einschalten gedrückt/, "the kill switch's bytes are in the copy, whichever file put them there");
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: the set is asked for once, though its answer comes late", async () => {
  const page = await esxWay({ delayMs: 1500 });
  await atPatch(page);
  assert.equal(await page.locator("#cee-patch-esx-no-set").isVisible(), true);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: an IPS patch that breaks the word sum is refused before the check", async () => {
  const page = await esxWay();
  await atTest(page, brokenIps());
  await page.click("#cee-patch-esx-run");
  await page.locator("#app-toasts .cee-toast.err", { hasText: "ergeben die 32-Bit-Wörter der .BSS nicht 0" }).waitFor();
  assert.equal(esx.seen.check, null, "no check ran");
  assert.equal(esx.seen.posts.includes("/check"), false);
  assert.equal(await page.locator("#cee-patch-esx-result").isVisible(), false, "nothing to save");
});

test("patcher-esx: the update test puts the copy alone on the card of the ESX-1's emulator, and the keys held on the drawing go with the start", async () => {
  const page = await esxWay();
  await atTest(page, JSON.stringify(await ownPatch()));
  await page.click("#cee-patch-esx-run");
  await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled);
  await closeToasts(page);
  await page.click("#cee-patch-esx-next");
  const copy = new Uint8Array(esx.seen.check.pair.subarray(UPLOAD + 512, UPLOAD + 512 + 0x200000));
  esx.seen.posts.length = 0;
  await page.click("#cee-patch-esx-afraid");
  await page.locator("#cee-area-emu").waitFor({ state: "visible" });
  const hint = page.locator("#cee-patch-hint");
  await hint.waitFor();
  assert.match(await hint.textContent(), /SYSTEM\.BSS liegt im Emulator auf der Karte.*PATTERN und STEP EDIT/);
  assert.equal(await page.locator("#cee-area-emu > :first-child").getAttribute("id"), "cee-patch-hint", "the hint stands above the emulator");
  assert.deepEqual(esx.seen.posts, ["/stop", "/firmware", "/sd/system"], "the ESX-1 stays off");
  assert.deepEqual(new Uint8Array(esx.seen.firmwareBody), upload(), "the emulator runs the user's own files");
  assert.deepEqual(new Uint8Array(esx.seen.system), copy, "the card holds the checked copy, the .BSS alone");
  assert.equal(await page.locator("#cee-esx").isVisible(), true);

  // PATTERN and STEP EDIT held on the drawing while the ESX-1 is off, then the power key: ND VerUp
  await page.click("#cee-esx-pattern");
  await page.click("#cee-esx-stepEdit");
  assert.equal(await page.getAttribute("#cee-esx-pattern", "aria-pressed"), "true");
  assert.equal(esx.seen.inputs.length, 0, "a key held for the start goes nowhere yet");
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.deepEqual(esx.seen.start, { held: [[9, 5], [10, 5]] });
  // letting go of the power key may reach the running ESX-1 as an input; nothing else is sent again before the start
  assert.deepEqual(esx.seen.posts.filter(p => p !== "/input"), ["/stop", "/firmware", "/sd/system", "/start"]);
  assert.equal(await page.getAttribute("#cee-esx-pattern", "data-held"), "false", "let go once it runs");
  await page.click("#cee-patch-hint-close");
  assert.equal(await page.locator("#cee-patch-hint").count(), 0);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: the update test stops at another .BSS on the emulator's card and names it", async () => {
  const page = await esxWay();
  await atTest(page, JSON.stringify(await ownPatch()));
  await runCheck(page);
  await closeToasts(page);
  await page.click("#cee-patch-esx-next");
  esx.seen.posts.length = 0;
  esx.hooks.otherBss = "OTHER.BSS";
  try {
    await page.click("#cee-patch-esx-afraid");
    await page.locator("#app-toasts .cee-toast.err", { hasText: "OTHER.BSS" }).waitFor();
  } finally {
    esx.hooks.otherBss = null;
  }
  assert.deepEqual(esx.seen.posts, ["/stop", "/firmware", "/sd/system"], "no start");
  assert.equal(await page.locator("#cee-patch-hint").count(), 0, "no hint for a test that did not get ready");
  assert.equal(await page.locator("#cee-area-patcher").isVisible(), true, "the Patcher stays");
  assert.equal(await page.isDisabled("#cee-patch-esx-afraid"), false, "it can be tried again");
  assert.deepEqual(errors(page).filter(e => !/status of 400/.test(e)), [], "but for the browser's line on the refused card");
});

test("patcher-esx: back to the original takes Korg's .BSS as it is, a changed one is refused", async () => {
  const page = await esxWay();
  await goal(page, "original");
  // another file with the head and the word sum of OS 1.02: one word up, the next one down
  const changed = Uint8Array.from(FILES.BSS);
  const view = new DataView(changed.buffer);
  view.setUint32(0x1000, (view.getUint32(0x1000) + 1) >>> 0);
  view.setUint32(0x1004, (view.getUint32(0x1004) - 1) >>> 0);
  await drop(page, { BFS: FILES.BFS, BSS: changed, BDS: FILES.BDS });
  await page.locator("#app-toasts .cee-toast.err", { hasText: "nicht Korgs unveränderte Datei" }).waitFor();
  assert.equal(await page.isDisabled("#cee-patch-esx-next"), true, "not for the way back");
  await closeToasts(page);
  await drop(page, FILES);
  await page.waitForFunction(() => !document.querySelector("#cee-patch-esx-next").disabled);
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-4:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-patch-esx-way li").count(), 2, "nothing to patch or test on the way back");
  assert.equal(await page.locator("#cee-patch-esx-afraid").isVisible(), false, "Korg's own OS needs no update test");
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("#cee-patch-esx-download")]);
  assert.equal(download.suggestedFilename(), "SYSTEM.BSS");
  assert.deepEqual(new Uint8Array(readFileSync(await download.path())), FILES.BSS);
  await page.locator("#cee-patch-esx-done h2", { hasText: "Zurück zu Korgs Original" }).waitFor();
  assert.equal(esx.seen.check, null);
  assert.deepEqual(errors(page), []);
});

test("patcher-esx: in the app Weiter loads Korg's firmware from Korg, and the ESX-1 in the emulator starts with it", async () => {
  const page = await esxWay({ init: {
    script: zip => {
      window.__GELUMPE_APP = { version: "0.0.0" };
      window.__korgAsked = [];
      window.__TAURI__ = { core: { invoke: async (command, args) => {
        if (command !== "korg_firmware") return null;
        window.__korgAsked.push(args);
        if (window.__korgAsked.length === 1) throw new Error("no net");
        return Uint8Array.from(atob(zip), c => c.charCodeAt(0)).buffer;
      } } };
    },
    args: Buffer.from(korgZip()).toString("base64"),
  } });
  await goal(page, "blech", { source: "original" });
  assert.equal(await page.getAttribute("#cee-patch-esx-source-original", "aria-checked"), "true", "Korg's firmware is the default");
  assert.match(await page.locator("#cee-patch-esx-source-original").textContent(), /Weiter lädt sie von Korg/);
  assert.equal(await page.getAttribute("#cee-patch-esx-licence-link", "href"), KORG_DOWNLOADS.esx.page);
  assert.equal(await page.locator("#cee-patch-esx-step-1 .ui-dropzone").isVisible(), false, "no field while Korg's is chosen");
  assert.deepEqual(await page.evaluate(() => window.__korgAsked), [], "nothing is loaded before Weiter");
  await page.click("#cee-patch-esx-next");
  await page.locator("#app-toasts .cee-toast.err", { hasText: "no net" }).waitFor();
  assert.equal(await page.locator("#cee-patch-esx-step-1").isVisible(), true, "a failed download stays at step 1");
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-2:not([hidden])").waitFor();
  assert.deepEqual(await page.evaluate(() => window.__korgAsked), [{ device: "esx" }, { device: "esx" }]);
  assert.match(await page.locator("#cee-patch-esx-file-info").textContent(), /ESX0102\.BFS, ESX0102\.BSS, ESX0102\.BDS: Korgs OS 1\.02 der ESX-1/);
  await page.locator("#app-toasts .cee-toast", { hasText: "Auch die ESX-1 im Emulator" }).waitFor();
  await closeToasts(page);
  await page.click("#cee-tab-emu");
  await pickModel(page, "esx");
  await page.locator(".cee-esx-frame #cee-emu-offer", { hasText: "Firmware geladen" }).waitFor();
  assert.deepEqual(page.errors.filter(e => !/status of 404/.test(e)), []);
});

test("patcher-esx: in the browser Weiter has Korg's zip downloaded, and the zip goes into the field as it is", async () => {
  const page = await esxWay({ init: { script: () => {
    window.__opened = [];
    HTMLAnchorElement.prototype.click = function () { window.__opened.push([this.href, this.target]); };
  } } });
  await goal(page, "original", { source: "original" });
  await page.click("#cee-patch-esx-next");
  assert.deepEqual(await page.evaluate(() => window.__opened), [[KORG_DOWNLOADS.esx.file, "_blank"]]);
  await page.locator("#cee-patch-esx-step-1 .ui-dropzone").waitFor();
  await page.setInputFiles("#cee-patch-esx-file", h.file("ESX_V102.zip", korgZip()));
  await page.locator("#cee-patch-esx-file-info", { hasText: "Korgs OS 1.02 der ESX-1" }).waitFor();
  await page.click("#cee-patch-esx-next");
  await page.locator("#cee-patch-esx-step-4:not([hidden])").waitFor();
  assert.equal((await page.evaluate(() => window.__opened)).length, 1, "files that are there are not loaded again");
  assert.deepEqual(errors(page), []);
});
