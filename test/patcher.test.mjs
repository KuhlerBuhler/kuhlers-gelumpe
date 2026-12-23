import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync, readdirSync, mkdtempSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { classify, convertStock, samplerHead, withHead, headFor, runsHacktribe, runningFolder, goalsFor, goalMismatch, folderOf, choosesDevice, hardwareOfFlow, HACKTRIBE_BLUE_SHA256, cardFolder, sampleFolder, loadBlechSet, itemsFor, hasDoom, DOOM_FILES, DOOM_FOLDER, BLECH_SET_URL, BLECH_FOLDER, checkName, checkDetail, checkProgress, clock, CHECK_HOLD, newFlow, step, allowed, verifiedReport, VERIFIED_URL, STOCK_SHA256, HACKTRIBE_SHA256, HACKTRIBE_PATCH_URL, VSB_SIZE, USB_NAME_URLS, optionFor, patchLabel, restoreOriginal, canRestore, KNOWN_ORIGINALS, oldHacktribe, ESX_SHA256, ESX_SET_URL, ESX_KILL_SWITCH_URL, ESX_SYSTEM, ESX_OS_SIZE } from "../src/patcher.mjs";
import { KILL_SWITCH } from "../data/hooks-esx.mjs";
import { applyPatches, splashPatch, patchesPresent, SPLASH_W, SPLASH_H } from "../src/patch.mjs";
import { sha256, esxPart, esxUpload } from "../src/firmware.mjs";
import { render, isText } from "../src/text.mjs";
import { asStock, makeFirmware, withHacktribeRun, makeEsxPart } from "./helpers.mjs";
import { expected, fixture, oldFile } from "./fixtures/bsdiff/data.mjs";

const FREE = 0x1a2100;
const pixels = flip => Uint8Array.from({ length: SPLASH_W * SPLASH_H }, (_, i) => ((i + flip) & 1));
const raw = bytes => ({ format: "gelumpe-patch", version: 1, id: "raw", changes: [{ file: FREE, bytes, expect: "" }] });

/** Two small patches of our own standing in for BLECH: a start image and a raw change over blank bytes. */
async function ours(vsb) {
  const rawPatch = raw("e12fff1e");
  rawPatch.changes[0].expect = await sha256(vsb.subarray(FREE, FREE + 4));
  return [splashPatch(pixels(0)), rawPatch];
}

test("a Hacktribe file without the patches is ready to be patched", async () => {
  const vsb = await makeFirmware();
  const res = await classify(vsb, await ours(vsb));
  assert.equal(res.kind, "hacktribe");
  assert.deepEqual(res.present, []);
});

test("a Hacktribe of 2023 or older, with its own code where BLECH's starts, sends the app to Korg's red original", async () => {
  const vsb = await makeFirmware();
  assert.equal(oldHacktribe(vsb), false);
  const old = Uint8Array.from(vsb);
  old.set([0x80, 0x00, 0x2d, 0xe9], 0x180100);     // push {r7}, the first word of Hacktribe 3e000ecc there
  assert.equal(oldHacktribe(old), true);
  const res = await classify(old, await ours(old));
  assert.deepEqual([res.kind, res.changed], ["unknown", "stock"]);
  assert.match(render(res.reasons[0]), /Hacktribe von 2023 oder älter/);
});

test("a file that already carries every patch is BLECH, one with some of them is partial", async () => {
  const vsb = await makeFirmware();
  const patches = await ours(vsb);
  const all = await applyPatches(vsb, patches);
  assert.equal(all.ok, true, all.reasons.join(" "));
  const done = await classify(all.bytes, patches);
  assert.deepEqual([done.kind, done.present], ["blech", ["splash", "raw"]]);
  const some = await applyPatches(vsb, [patches[0]]);
  const half = await classify(some.bytes, patches);
  assert.deepEqual([half.kind, half.present], ["partial", ["splash"]]);
  assert.deepEqual((await patchesPresent(vsb, patches)).map(p => p.present), [false, false]);
});

test("the original Korg file is told apart by its hash, before any structure is looked at", async () => {
  const vsb = await makeFirmware();
  assert.equal((await classify(vsb, [], await sha256(vsb))).kind, "stock");
  assert.match(STOCK_SHA256, /^[0-9a-f]{64}$/);
});

test("Korg's build: the unchanged original is stock, an edited one is refused, one that already carries BLECH reads as BLECH", async () => {
  const hack = await makeFirmware();
  const stock = asStock(hack);
  const patches = [{ ...(await ours(hack))[1], builds: ["hacktribe", "stock"] }];
  assert.equal((await classify(stock, patches, await sha256(stock))).kind, "stock");
  const edited = Uint8Array.from(stock);
  edited[0x1000] ^= 1;
  const res = await classify(edited, patches);
  assert.equal(res.kind, "unknown");
  assert.match(render(res.reasons[0]), /nicht die unveränderte Datei/);
  assert.equal(res.changed, "stock", "the app loads Korg's red original for this");
  const done = await applyPatches(stock, patches);
  assert.equal(done.ok, true, done.reasons.join(" "));
  const again = await classify(done.bytes, patches);
  assert.deepEqual([again.kind, again.present], ["blech", ["raw"]]);
});

test("a file of the wrong size or without the measured layout is refused with the reason", async () => {
  assert.deepEqual(await classify(new Uint8Array(1000), []), { kind: "wrong-size", size: 1000, sha256: await sha256(new Uint8Array(1000)), reasons: [], present: [] });
  const res = await classify(new Uint8Array(VSB_SIZE), []);
  assert.equal(res.kind, "unknown");
  assert.ok(res.reasons.length > 0);
});

test("the card folder is the one the running firmware reads: Hacktribe's own, or Korg's for the original", () => {
  assert.equal(cardFolder("hacktribe"), "KORG/hacktribe/System/");
  assert.equal(cardFolder("blech"), "KORG/hacktribe/System/");
  assert.equal(cardFolder("stock"), "KORG/electribe sampler/System/");
});

test("check ids and details come out as words", () => {
  assert.equal(render(checkName("boot:normal")), "Start bis zum Hauptbildschirm");
  assert.equal(render(checkName("start_mode:00000400")), "Startmodus");
  assert.equal(render(checkName("something:new")), "something:new");
  assert.equal(render(checkDetail("ok")), "ok");
  assert.equal(render(checkDetail({ code: [["0x10", 4]], data: [["0x20", 2]] })), "Geändert in der Startphase: Code an 0x10 (4 Byte), Daten an 0x20 (2 Byte)");
});

test("the card folders: the one the running firmware reads now, and the one BLECH reads after the update", () => {
  assert.equal(sampleFolder("hacktribe"), "KORG/hacktribe/");
  assert.equal(sampleFolder("stock"), "KORG/electribe sampler/");
  assert.equal(BLECH_FOLDER, "blechtribe");
});

const readFile = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const BLECH_SET = await loadBlechSet(async url => readFile(url));
const BLECH = BLECH_SET.items;

test("Doom's files are offered when the set carries the loader, and they exist in third_party/doom", () => {
  assert.equal(hasDoom(BLECH_SET), true);
  assert.equal(hasDoom({ items: [{ id: "mfx-switch" }] }), false);
  assert.equal(DOOM_FOLDER, "KORG/blechtribe/Doom/");
  for (const file of DOOM_FILES) assert.ok(existsSync(new URL(`../${file}`, import.meta.url)), file);
});

test("itemsFor: the items of a set that apply to a build, one per id", () => {
  const set = { items: [{ id: "a" }, { id: "f" }, { id: "f" }], patches: [{ id: "a", builds: ["hacktribe", "stock"] }, { id: "f", builds: ["hacktribe"] }, { id: "f", builds: ["stock"] }] };
  assert.deepEqual(itemsFor(set, "hacktribe"), [set.items[0], set.items[1]]);
  assert.deepEqual(itemsFor(set, "stock"), [set.items[0], set.items[2]]);
  assert.deepEqual(itemsFor(BLECH_SET, "stock").map(p => p.id), ["splash-editor", "mfx-switch", "pattern-switch", "tap-motion", "note-assistant", "dice", "pad-colors", "load-bar", "sample-errors", "sample-swap", "script-runtime", "blechtribe", "splash", "blech-theme", "preset-tables", "fx-catalog", "synth-filters", "power-off", "last-pattern", "init-pattern", "stereo-pad", "tube-curve", "ifx-quiet", "ht-osc", "grooves-scales", "beat-eighth", "touch-scale-zero", "value-popup", "stage2-memory", "native-recording-dsp", "dsp-sender", "voice-refresh", "update-guard", "usb-interrupts", "blech-version", "doom-loader", "import-slots", "egg-sample", "blech-sysex"]);
  assert.equal(itemsFor(BLECH_SET, "stock").length, itemsFor(BLECH_SET, "hacktribe").length + 3, "the synth filters, the Hacktribe oscillators and the grooves and scales are for Korg's build only");
});

test("BLECH is the set data/patches/blech.json: every patch it lists, in its order, with its id and a label from the app's tables", async () => {
  assert.equal(BLECH_SET_URL, "data/patches/blech.json");
  const listed = readFile(BLECH_SET_URL).patches;
  assert.deepEqual(BLECH.map(p => p.url), listed);
  assert.ok(BLECH.length > 3, "the whole set, not three of its patches");
  for (const id of ["splash-editor", "mfx-switch", "pattern-switch", "tap-motion", "note-assistant", "dice", "pad-colors", "load-bar", "sample-errors", "sample-swap", "script-runtime", "blechtribe", "splash", "blech-theme", "preset-tables", "synth-filters", "power-off", "blech-sysex"]) assert.ok(BLECH.some(p => p.id === id), id);
  BLECH.forEach((p, i) => {
    const file = readFile(p.url);
    assert.equal(p.id, file.id);
    assert.ok(isText(p.label), `${p.id} is named in the app's tables, not by the German name in its file`);
    assert.equal(BLECH_SET.patches[i].id, p.id);
  });
});

test("a set that is not a patch set is refused with its address", async () => {
  await assert.rejects(loadBlechSet(async () => ({ format: "gelumpe-patch", version: 1 })), /data\/patches\/blech\.json ist kein Patch-Set/);
  await assert.rejects(loadBlechSet(async () => ({ format: "gelumpe-patch-set", version: 1, patches: [] })), /kein Patch-Set/);
});

const hacktribe = { kind: "hacktribe", size: VSB_SIZE, reasons: [], present: [] };
const checks = ok => ({ ok, checks: [{ id: "boot:normal", ok: true, detail: "x" }, { id: "kill_switch", ok, detail: "y" }] });

const snapshot = (done, total, groups) => ({ state: "running", total, done, ok: done, fail: 0, groups });
const group = (id, name, state, ok = 0, fail = 0) => ({ id, name, total: 1, done: state === "done" || state === "failed" ? 1 : 0, state, ok, fail });

test("checkProgress: the bar is real work done over total, the groups carry a short state, nothing else", () => {
  const p = checkProgress(snapshot(40, 160, [group("a", "Start", "done", 42, 0), group("b", "Menü", "failed", 3, 2), group("c", "Würfeln", "running"), group("d", "Ladebalken", "waiting")]));
  assert.equal(p.value, 25);
  assert.equal(render(p.text), "40 von 160");
  assert.deepEqual(p.groups.map(g => [g.name, g.state, render(g.text)]), [["Start", "done", "42/42"], ["Menü", "failed", "2 fehlgeschlagen"], ["Würfeln", "running", "läuft"], ["Ladebalken", "waiting", ""]]);
});

test("checkProgress: never 100 before the result, and a snapshot that is not a running one shows nothing", () => {
  assert.equal(checkProgress(snapshot(160, 160, [])).value, CHECK_HOLD);
  assert.equal(checkProgress({ ...snapshot(5, 10, []), state: "done" }), null, "left over from the run before");
  assert.equal(checkProgress({ state: "idle" }), null);
  assert.equal(checkProgress(null), null);
  assert.equal(checkProgress(snapshot(0, 0, [])), null);
});

test("clock: minutes and seconds", () => {
  assert.equal(clock(0), "0:00");
  assert.equal(clock(83_400), "1:23");
  assert.equal(clock(-5), "0:00");
});

test("flow: only a Hacktribe file can be patched; every other kind is rejected with its kind kept", () => {
  for (const kind of ["blech", "partial", "unknown", "wrong-size"]) {
    const flow = step(newFlow(), { type: "input", input: { ...hacktribe, kind } });
    assert.equal(flow.phase, "rejected");
    assert.equal(flow.input.kind, kind);
    assert.deepEqual(allowed(flow), { patch: false, download: false, test: false, busy: false });
  }
  const ready = step(newFlow(), { type: "input", input: hacktribe });
  assert.equal(ready.phase, "ready");
  assert.equal(allowed(ready).patch, true);
  assert.equal(allowed(ready).download, false);
});

const stockInput = { ...hacktribe, kind: "stock" };

test("flow: Korg's original is ready for BLECH directly, with the stock card folder", () => {
  let flow = step(newFlow(), { type: "input", input: stockInput });
  assert.deepEqual([flow.phase, flow.origin, flow.route], ["ready", "stock", "direct"]);
  assert.deepEqual(flow.steps.map(s => [s.id, s.status]), [["read", "ok"]]);
  assert.equal(allowed(flow).patch, true);
  assert.equal(cardFolder(flow.origin), "KORG/electribe sampler/System/");
  flow = step(flow, { type: "patching", patches: BLECH });
  assert.deepEqual(flow.steps.map(s => s.id).slice(0, 2), ["read", "patch:splash-editor"]);
  assert.equal(step(flow, { type: "route", route: "hacktribe", input: stockInput }), flow, "no change of route while it runs");
});

test("flow: the Hacktribe route waits for the user's hacktribe-2.patch, then goes on as a Hacktribe file with the stock card folder", () => {
  let flow = step(newFlow(), { type: "input", input: stockInput });
  flow = step(flow, { type: "route", route: "hacktribe", input: stockInput });
  assert.deepEqual([flow.phase, flow.origin, flow.route], ["needs-patch", "stock", "hacktribe"]);
  assert.deepEqual(allowed(flow), { patch: false, download: false, test: false, busy: false });
  assert.equal(step(flow, { type: "patching", patches: BLECH }), flow, "nothing to patch before the conversion");
  flow = step(flow, { type: "convert-failed", message: "falsche Datei" });
  assert.deepEqual([flow.phase, flow.error], ["needs-patch", "falsche Datei"]);
  flow = step(flow, { type: "converted", input: hacktribe, detail: "SHA-256 abc" });
  assert.deepEqual([flow.phase, flow.origin, flow.route, flow.error], ["ready", "stock", "hacktribe", null]);
  assert.deepEqual(flow.steps.map(s => [s.id, s.status]), [["read", "ok"], ["convert", "ok"]]);
  assert.equal(allowed(flow).patch, true);
  assert.equal(cardFolder(flow.origin), "KORG/electribe sampler/System/");
  flow = step(flow, { type: "patching", patches: BLECH });
  assert.deepEqual(flow.steps.map(s => s.id).slice(0, 3), ["read", "convert", "patch:splash-editor"], "the conversion stays in the list");
  const back = step(step(newFlow(), { type: "input", input: stockInput }), { type: "route", route: "direct", input: stockInput });
  assert.deepEqual([back.phase, back.route, back.steps.map(s => s.id)], ["ready", "direct", ["read"]], "back to the direct route");
  assert.equal(step(newFlow(), { type: "converted", input: hacktribe }).phase, "empty", "a conversion without a waiting original is ignored");
  assert.equal(step(step(newFlow(), { type: "input", input: hacktribe }), { type: "convert-failed", message: "x" }).error, null);
  assert.equal(step(newFlow(), { type: "input", input: hacktribe }).origin, "hacktribe");
  const hack = step(newFlow(), { type: "input", input: hacktribe });
  assert.equal(step(hack, { type: "route", route: "direct", input: stockInput }), hack, "a Hacktribe file has no route to choose");
});

test("flow: download and emulator test open only after the emulator check passed", () => {
  let flow = step(newFlow(), { type: "input", input: hacktribe });
  assert.equal(step(flow, { type: "downloaded" }), flow, "no download before patching");
  flow = step(flow, { type: "patching", patches: BLECH });
  assert.deepEqual(flow.steps.map(s => s.id), ["read", ...BLECH.map(p => `patch:${p.id}`), "check"]);
  assert.equal(allowed(flow).busy, true);
  assert.equal(step(flow, { type: "checking" }), flow, "not while a patch is still open");
  for (const p of BLECH) flow = step(flow, { type: "patch", id: p.id, ok: true, detail: "" });
  flow = step(flow, { type: "checking" });
  assert.equal(flow.phase, "checking");
  assert.equal(allowed(flow).download, false);
  flow = step(flow, { type: "checked", report: checks(true) });
  assert.equal(flow.phase, "passed");
  assert.deepEqual({ ...flow.steps.at(-1), label: render(flow.steps.at(-1).label), detail: render(flow.steps.at(-1).detail) }, { id: "check", label: "Prüfung im Emulator", status: "ok", detail: "2 von 2 bestanden" });
  assert.deepEqual(allowed(flow), { patch: false, download: true, test: true, busy: false });
  flow = step(flow, { type: "downloaded" });
  assert.equal(flow.phase, "downloaded");
  assert.equal(allowed(flow).download, true);
});

test("flow: a cancelled check leaves no result and the copy can be patched again", () => {
  let flow = step(newFlow(), { type: "input", input: hacktribe });
  assert.equal(step(flow, { type: "cancelled" }), flow, "only a running check can be cancelled");
  const read = flow.steps;
  flow = step(flow, { type: "patching", patches: BLECH });
  for (const p of BLECH) flow = step(flow, { type: "patch", id: p.id, ok: true, detail: "" });
  flow = step(step(flow, { type: "checking" }), { type: "cancelled" });
  assert.deepEqual([flow.phase, flow.report, flow.error, flow.steps], ["ready", null, null, read]);
  assert.deepEqual([allowed(flow).patch, allowed(flow).download, allowed(flow).busy], [true, false, false]);
});

test("flow: a failed check or patch blocks the download and can be run again", () => {
  let flow = step(newFlow(), { type: "input", input: hacktribe });
  flow = step(flow, { type: "patching", patches: BLECH });
  flow = step(flow, { type: "patch", id: "splash-editor", ok: false, detail: "andere Bytes" });
  assert.equal(step(flow, { type: "checking" }), flow);
  flow = step(flow, { type: "error", message: "Der Emulator antwortet nicht." });
  assert.equal(flow.phase, "failed");
  assert.equal(flow.error, "Der Emulator antwortet nicht.");
  assert.deepEqual([allowed(flow).download, allowed(flow).patch], [false, true]);

  flow = step(flow, { type: "patching", patches: BLECH });
  for (const p of BLECH) flow = step(flow, { type: "patch", id: p.id, ok: true, detail: "" });
  flow = step(flow, { type: "checking" });
  flow = step(flow, { type: "checked", report: checks(false) });
  assert.equal(flow.phase, "failed");
  assert.equal(flow.steps.at(-1).status, "error");
  assert.equal(render(flow.steps.at(-1).detail), "1 von 2 nicht bestanden");
  assert.equal(allowed(flow).download, false);
  assert.equal(step(flow, { type: "downloaded" }), flow);
});

test("flow: a new file mid-run is ignored, after it a new file starts over", () => {
  let flow = step(newFlow(), { type: "input", input: hacktribe });
  flow = step(flow, { type: "patching", patches: BLECH });
  assert.equal(step(flow, { type: "input", input: hacktribe }), flow);
  flow = step(flow, { type: "error", message: "x" });
  const fresh = step(flow, { type: "input", input: { ...hacktribe, kind: "unknown" } });
  assert.deepEqual([fresh.phase, fresh.steps, fresh.error], ["rejected", [], null]);
  assert.deepEqual(step(flow, { type: "reset" }), newFlow());
});

// ---- the user's own hacktribe-2.patch ---------------------------------------------------------------
// The made-up patch is written by bsdiff4 (test/fixtures/bsdiff/make.py); the hashes of the page are parameters here.
const patchBytes = () => fixture("./patch/edit.patch");
const fixtureHashes = { stockHash: expected.patch.old, targetHash: expected.patch.new };

test("convertStock: the original and a bsdiff patch make the file whose hash is the target", async () => {
  const res = await convertStock(oldFile(), patchBytes(), fixtureHashes);
  assert.equal(res.ok, true, res.reason);
  assert.equal(res.sha256, expected.patch.new);
  assert.equal(res.bytes.length, VSB_SIZE);
});

test("convertStock: the file has to be the original, the patch a bsdiff patch for a VSB, the result the known Hacktribe file", async () => {
  const other = oldFile();
  other[5] ^= 1;
  assert.match(render((await convertStock(other, patchBytes(), fixtureHashes)).reason), /nicht die originale/);
  const notPatch = patchBytes().slice();
  notPatch[0] = 0x58;
  assert.match(render((await convertStock(oldFile(), notPatch, fixtureHashes)).reason), /BSDIFF40/);
  assert.match(render((await convertStock(oldFile(), new Uint8Array(2 << 20), fixtureHashes)).reason), /falsche Datei/);
  const small = new Uint8Array(32);
  small.set(Array.from("BSDIFF40", c => c.charCodeAt(0)));
  small[24] = 5;                                                   // announces a 5-byte result
  assert.match(render((await convertStock(oldFile(), small, fixtureHashes)).reason), /nicht hacktribe-2\.patch/);
  assert.match(render((await convertStock(oldFile(), patchBytes(), { ...fixtureHashes, targetHash: "0".repeat(64) })).reason), /nicht die bekannte Hacktribe-2\.02-Datei/);
  assert.match(render((await convertStock(oldFile(), patchBytes().subarray(0, 100), fixtureHashes)).reason), /abgeschnitten/);
});

test("the known hashes and the link: Hacktribe's file on the web, the patch never shipped", () => {
  assert.match(HACKTRIBE_SHA256, /^[0-9a-f]{64}$/);
  assert.notEqual(HACKTRIBE_SHA256, STOCK_SHA256);
  assert.equal(HACKTRIBE_PATCH_URL, "https://github.com/bangcorrupt/hacktribe/raw/main/patch/hacktribe-2.patch");
  for (const dir of ["../data", "../assets", "../site", "../src"]) {
    assert.equal(readdirSync(new URL(`${dir}/`, import.meta.url), { recursive: true }).some(f => /hacktribe-2\.patch$/.test(f)), false, `${dir} holds no copy of it`);
  }
});

// With your own files: E2_VSB (Hacktribe) and E2_STOCK_VSB (Korg 2.02), as in test/local.test.mjs.
const VSB = process.env.E2_VSB;
const STOCK = process.env.E2_STOCK_VSB;

test("your Hacktribe file takes the real BLECH patches and then reads as BLECH", { skip: VSB ? false : "E2_VSB not set" }, async () => {
  const { patches } = BLECH_SET;
  const vsb = new Uint8Array(readFileSync(VSB));
  const before = await classify(vsb, patches);
  if (before.kind === "blech") return;             // a file that is BLECH already has nothing to apply
  assert.equal(before.kind, "hacktribe");
  const res = await applyPatches(vsb, patches);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal((await classify(res.bytes, patches)).kind, "blech");
  const some = await applyPatches(vsb, patches.slice(0, 2));
  const half = await classify(some.bytes, patches);
  assert.deepEqual([half.kind, half.present], ["partial", patches.slice(0, 2).map(p => p.id)], "a file with two of the five reads as partial");
});

test("your Hacktribe file: the page's result is apply.mjs --set data/patches/blech.json, byte for byte", { skip: VSB ? false : "E2_VSB not set" }, async () => {
  const vsb = new Uint8Array(readFileSync(VSB));
  if ((await classify(vsb, BLECH_SET.patches)).kind === "blech") return;
  const res = await applyPatches(vsb, BLECH_SET.patches);
  assert.equal(res.ok, true, res.reasons.join(" "));
  const dir = mkdtempSync(join(tmpdir(), "cee-patcher-"));
  try {
    const out = join(dir, "NEW.VSB");
    execFileSync(process.execPath, [fileURLToPath(new URL("../tools/patch/apply.mjs", import.meta.url)), "--vsb", VSB, "--set", fileURLToPath(new URL(`../${BLECH_SET_URL}`, import.meta.url)), "--out", out], { stdio: "pipe" });
    assert.equal(await sha256(res.bytes), await sha256(new Uint8Array(readFileSync(out))));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

const LANG_DE = fileURLToPath(new URL("../data/patches/lang-de.json", import.meta.url));

test("your Hacktribe file with German menus: the page's result is apply.mjs --set blech.json --patch lang-de.json, byte for byte", { skip: !VSB ? "E2_VSB not set" : existsSync(LANG_DE) ? false : "data/patches/lang-de.json not built" }, async () => {
  const vsb = new Uint8Array(readFileSync(VSB));
  if ((await classify(vsb, BLECH_SET.patches)).kind === "blech") return;
  const res = await applyPatches(vsb, [...BLECH_SET.patches, JSON.parse(readFileSync(LANG_DE, "utf8"))]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  const dir = mkdtempSync(join(tmpdir(), "cee-patcher-"));
  try {
    const out = join(dir, "NEW.VSB");
    execFileSync(process.execPath, [fileURLToPath(new URL("../tools/patch/apply.mjs", import.meta.url)), "--vsb", VSB, "--set", fileURLToPath(new URL(`../${BLECH_SET_URL}`, import.meta.url)), "--patch", LANG_DE, "--out", out], { stdio: "pipe" });
    assert.equal(await sha256(res.bytes), await sha256(new Uint8Array(readFileSync(out))));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("your original Korg 2.02 file is recognised as the original",{ skip: STOCK ? false : "E2_STOCK_VSB not set" }, async () => {
  assert.equal((await classify(new Uint8Array(readFileSync(STOCK)), [])).kind, "stock");
});

test("your Korg 2.02 takes BLECH directly, reads as BLECH afterwards, and every patch of its variant is in", { skip: STOCK ? false : "E2_STOCK_VSB not set" }, async () => {
  const stock = new Uint8Array(readFileSync(STOCK));
  const res = await applyPatches(stock, BLECH_SET.patches);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual([...new Set(res.spans.map(s => s.patch))], itemsFor(BLECH_SET, "stock").map(p => p.id).filter(id => id !== "fx-catalog"), "the catalog writes userData, outside the spans");
  const after = await classify(res.bytes, BLECH_SET.patches);
  assert.deepEqual([after.kind, after.present], ["blech", itemsFor(BLECH_SET, "stock").map(p => p.id)]);
});

// With the user's own hacktribe-2.patch as well: E2_HACKTRIBE_PATCH, from Hacktribe's repository (never in this one).
const PATCH_FILE = process.env.E2_HACKTRIBE_PATCH;

test("your Korg 2.02 and your hacktribe-2.patch make the known Hacktribe 2.02", { skip: STOCK && PATCH_FILE ? false : "E2_STOCK_VSB and E2_HACKTRIBE_PATCH not set" }, async () => {
  const res = await convertStock(new Uint8Array(readFileSync(STOCK)), new Uint8Array(readFileSync(PATCH_FILE)));
  assert.equal(res.ok, true, res.reason);
  assert.equal(res.sha256, HACKTRIBE_SHA256);
});

test("the blue original selects the synth route and its update directory", async () => {
  const vsb = new Uint8Array(VSB_SIZE);
  vsb.set([0x45, 0x32, 0], 0x10);
  vsb.fill(0xff, 0x170100, 0x170140); // Korg's blue leaves Hacktribe's code run erased
  const patch = { ...raw("e12fff1e"), builds: ["synth"] };
  patch.changes[0].expect = await sha256(vsb.subarray(FREE, FREE + 4));
  const originalHash = await sha256(vsb);
  const kind = await classify(vsb, [patch], STOCK_SHA256, originalHash);
  assert.equal(kind.kind, "synth");
  const flow = step(newFlow(), { type: "input", input: kind });
  assert.equal(flow.origin, "synth");
  assert.equal(flow.phase, "ready");
  assert.equal(allowed(flow).patch, true);
  assert.equal(cardFolder("synth"), "KORG/electribe/System/");
  const changed = Uint8Array.from(vsb);
  changed[0x1000] = 1;
  const altered = await classify(changed, [patch], STOCK_SHA256, originalHash);
  assert.equal(altered.kind, "unknown");
  assert.equal(altered.changed, "synth", "the app loads Korg's blue original for this");
  assert.match(render(altered.reasons[0]), /nicht Korgs unveränderte SYSTEM\.VSB 2\.02 der blauen.*aus Korgs Zip/);
  assert.equal(altered.sha256, await sha256(changed), "the file's checksum goes with the answer");
  // the bug report of 1.3.3: a blue file whose run at 0x170100 is neither erased nor Hacktribe's got a Hacktribe fingerprint message
  const odd = Uint8Array.from(vsb);
  odd.fill(0x11, 0x170100, 0x170140);
  const oddKind = await classify(odd, [patch], STOCK_SHA256, originalHash);
  assert.deepEqual([oddKind.kind, oddKind.reasons.map(render).join(" ").includes("Hacktribe")], ["unknown", false]);
  assert.match(render(oddKind.reasons[0]), /blauen Electribe 2/);
  const patched = await applyPatches(vsb, [patch]);
  assert.equal(patched.ok, true);
  assert.equal((await classify(patched.bytes, [patch], STOCK_SHA256, originalHash)).kind, "blech");
});

test("Hacktribe with the blue head is Hacktribe for the blue: patched with the Sampler head, checked on the blue, into KORG/hacktribe", async () => {
  const vsb = withHacktribeRun(await makeFirmware());
  vsb.set([0x45, 0x32, 0x53], 0x10);
  vsb[0x2e] = 0x24;
  const blue = withHead(vsb, "blue");
  assert.deepEqual([...blue.keys()].filter(i => blue[i] !== vsb[i]), [0x12, 0x2e], "only the two head bytes change");
  assert.deepEqual(samplerHead(blue), vsb, "the Sampler head is the red file's head");
  const red = await classify(vsb, await ours(vsb));
  const kind = await classify(blue, await ours(blue));
  assert.deepEqual([red.kind, red.hardware, kind.kind, kind.hardware], ["hacktribe", "red", "hacktribe", "blue"]);
  const flow = step(newFlow(), { type: "input", input: kind });
  assert.deepEqual([flow.phase, flow.origin, flow.device, choosesDevice(flow)], ["ready", "hacktribe", "blue", true]);
  assert.equal(headFor(flow), "sampler", "Hacktribe running on the blue takes only the Sampler head");
  assert.equal(hardwareOfFlow(flow), "blue");
  assert.equal(folderOf(flow), "KORG/hacktribe/System/", "Hacktribe on the blue reads where it does on the red");
  assert.deepEqual(step(flow, { type: "patching", patches: [{ id: "x", label: "x" }] }).steps.map(s => s.id), ["read", "head", "patch:x", "check"]);
  const onRed = step(newFlow(), { type: "input", input: red });
  assert.deepEqual([onRed.device, headFor(onRed), hardwareOfFlow(onRed)], ["red", null, null], "the red's file as it is");
  const toBlue = step(onRed, { type: "device", device: "blue" });
  assert.deepEqual([toBlue.device, hardwareOfFlow(toBlue), folderOf(toBlue)], ["blue", "blue", "KORG/hacktribe/System/"]);
  assert.match(HACKTRIBE_BLUE_SHA256, /^2b2e1c2f[0-9a-f]{56}$/);
});

test("Korg's red file with hacktribe-2.patch for the blue gets the blue head and goes to KORG/electribe, the direct route stays red", () => {
  const stock = { kind: "stock", size: VSB_SIZE, reasons: [], present: [] };
  let flow = step(newFlow(), { type: "input", input: stock });
  assert.deepEqual([flow.device, choosesDevice(flow)], ["red", false], "BLECH straight onto Korg's Sampler code runs on the red only");
  assert.equal(step(flow, { type: "device", device: "blue" }), flow);
  flow = step(flow, { type: "route", route: "hacktribe", input: stock });
  flow = step(flow, { type: "device", device: "blue" });
  assert.deepEqual([flow.phase, flow.device], ["needs-patch", "blue"]);
  flow = step(flow, { type: "converted", input: { kind: "hacktribe", size: VSB_SIZE, reasons: [], present: [], hardware: "red" } });
  assert.deepEqual([flow.phase, flow.device, headFor(flow), hardwareOfFlow(flow), folderOf(flow)], ["ready", "blue", "blue", "blue", "KORG/electribe/System/"]);
  const red = step(flow, { type: "device", device: "red" });
  assert.deepEqual([headFor(red), folderOf(red)], [null, "KORG/electribe sampler/System/"]);
  const patching = step(flow, { type: "patching", patches: [{ id: "x", label: "x" }] });
  assert.deepEqual(patching.steps.map(s => s.id), ["read", "convert", "head", "patch:x", "check"]);
  assert.equal(step(patching, { type: "device", device: "red" }), patching, "no change while it runs");
  const passed = step(step(patching, { type: "patch", id: "x", ok: true }), { type: "untested" });
  const changed = step(passed, { type: "device", device: "red" });
  assert.deepEqual([changed.phase, changed.steps.map(s => s.id)], ["ready", ["read", "convert"]], "a copy for the other Electribe is made again");
  const synth = step(newFlow(), { type: "input", input: { kind: "synth", size: VSB_SIZE, reasons: [], present: [] } });
  assert.deepEqual([synth.device, choosesDevice(synth), hardwareOfFlow(synth)], ["blue", false, null]);
});

test("a copy that passed before is not checked again, any other copy is", async () => {
  const input = Uint8Array.of(1, 2, 3);
  const output = Uint8Array.of(1, 2, 4);
  const list = { format: "gelumpe-verified", version: 1, results: [{ input: await sha256(input), output: await sha256(output), set: "blech", checks: 87, date: "2026-10-17" }] };
  const report = await verifiedReport(input, output, list);
  assert.equal(report.ok, true);
  assert.deepEqual(report.checks.map(c => [c.id, c.ok]), [["verified", true]]);
  assert.match(render(report.checks[0].detail), /87 Prüfungen/);
  assert.equal(render(checkName("verified")), "Schon geprüft");
  assert.equal(await verifiedReport(input, Uint8Array.of(9), list), null, "a different result");
  assert.equal(await verifiedReport(Uint8Array.of(9), output, list), null, "a different input");
  assert.equal(await verifiedReport(input, output, null), null);
  assert.equal(await verifiedReport(input, output, { ...list, format: "x" }), null);
  assert.equal(await verifiedReport(input, output, list, "blue"), null, "checked on the red, not on the blue");
  const blue = { ...list, results: [{ ...list.results[0], hardware: "blue" }] };
  assert.equal((await verifiedReport(input, output, blue, "blue")).ok, true);
  assert.equal(await verifiedReport(input, output, blue), null, "checked on the blue, not on the red");
});

test("the list of checked copies holds only hashes", () => {
  const list = JSON.parse(readFileSync(fileURLToPath(new URL(`../${VERIFIED_URL}`, import.meta.url)), "utf8"));
  assert.equal(list.format, "gelumpe-verified");
  for (const r of list.results) {
    assert.match(r.input, /^[0-9a-f]{64}$/);
    assert.match(r.output, /^[0-9a-f]{64}$/);
    assert.ok(r.checks > 0);
  }
});

test("a copy that passed the quick check can be checked thoroughly, and only then", () => {
  const quick = { ok: true, checks: [{ id: "header", ok: true }, { id: "quick", ok: true }] };
  let f = { ...newFlow(), phase: "passed", report: quick, steps: [{ id: "check", label: "Prüfung im Emulator", status: "ok", detail: "" }] };
  f = step(f, { type: "recheck" });
  assert.equal(f.phase, "checking");
  assert.equal(f.report, null);
  assert.equal(f.steps.find(s => s.id === "check").status, "todo");
  f = step(f, { type: "checked", report: { ok: false, checks: [{ id: "menu:x", ok: false }] } });
  assert.equal(f.phase, "failed");
  assert.equal(allowed(f).download, false, "a thorough check that fails takes the download away");
  assert.equal(step({ ...newFlow(), phase: "ready" }, { type: "recheck" }).phase, "ready");
  assert.equal(render(checkName("quick")), "Kurzprüfung");
});

test("the way the page shows follows the flow: the step it is at is current, the ones before done, a failed check is the error", async () => {
  const { wayOf, newFlow, WAY } = await import("../src/patcher.mjs");
  const states = phase => wayOf({ ...newFlow(), phase, report: phase === "failed" ? { ok: false, checks: [] } : null }).map(s => s.state);
  assert.equal(WAY.length, 4);
  assert.deepEqual(states("empty"), ["current", "todo", "todo", "todo"]);
  assert.deepEqual(states("ready"), ["done", "current", "todo", "todo"]);
  assert.deepEqual(states("checking"), ["done", "done", "current", "todo"]);
  assert.deepEqual(states("failed"), ["done", "done", "error", "todo"]);
  assert.deepEqual(states("passed"), ["done", "done", "done", "current"]);
  assert.deepEqual(states("downloaded"), ["done", "done", "done", "done"]);
  assert.deepEqual(states("rejected"), ["error", "todo", "todo", "todo"]);
});

test("no test: the patched copy goes on without a report and says so; a new run clears that", async () => {
  const { step, newFlow } = await import("../src/patcher.mjs");
  let flow = step(newFlow(), { type: "input", input: { kind: "hacktribe", size: 1, reasons: [], present: [] } });
  flow = step(flow, { type: "patching", patches: [{ id: "a", label: "A" }] });
  assert.equal(step(flow, { type: "untested" }).phase, "patching", "not before every patch went on");
  flow = step(flow, { type: "patch", id: "a", ok: true });
  flow = step(flow, { type: "untested" });
  assert.equal(flow.phase, "passed");
  assert.equal(flow.untested, true);
  assert.equal(flow.steps.find(s => s.id === "check").status, "skip");
  assert.equal(step(flow, { type: "downloaded" }).phase, "downloaded");
});

test("an untested copy can be patched again, with a test; a tested one cannot", async () => {
  const { step, newFlow, allowed } = await import("../src/patcher.mjs");
  let flow = step(newFlow(), { type: "input", input: { kind: "hacktribe", size: 1, reasons: [], present: [] } });
  flow = step(step(flow, { type: "patching", patches: [{ id: "a", label: "A" }] }), { type: "patch", id: "a", ok: true });
  const untested = step(flow, { type: "untested" });
  assert.equal(allowed(untested).patch, true);
  assert.equal(step(untested, { type: "patching", patches: [] }).untested, false);
  const tested = step(step(flow, { type: "checking" }), { type: "checked", report: { ok: true, checks: [{ id: "x", ok: true }] } });
  assert.equal(allowed(tested).patch, false);
});

test("the optional device name: off the sets, one variant per build, and picking it again makes the copy anew", () => {
  const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
  const variants = USB_NAME_URLS.map(read);
  assert.deepEqual(["hacktribe", "stock", "synth"].map(build => optionFor(variants, build)?.builds), [["hacktribe", "stock"], ["hacktribe", "stock"], ["synth"]]);
  assert.equal(optionFor(variants, "other"), null);
  const input = { kind: "hacktribe", size: VSB_SIZE, reasons: [], present: [] };
  const ready = step(newFlow(), { type: "input", input });
  assert.equal(step(ready, { type: "options" }), ready, "nothing made yet: nothing to drop");
  const patching = step(ready, { type: "patching", patches: [{ id: "usb-name", label: "x" }] });
  assert.equal(step(patching, { type: "options" }), patching, "no change while it runs");
  const passed = step(step(patching, { type: "patch", id: "usb-name", ok: true }), { type: "untested" });
  const again = step(passed, { type: "options" });
  assert.deepEqual([again.phase, again.untested, again.steps.map(s => s.id)], ["ready", false, ["read"]]);
});

test("a patch label follows the build where the variants differ, and a patch the page does not know keeps its file's name", () => {
  assert.equal(render(patchLabel({ id: "blechtribe", builds: ["stock"] })), "Kartenordner blechtribe statt electribe sampler");
  assert.equal(render(patchLabel({ id: "blechtribe", builds: ["synth"] })), "Kartenordner blechtribe statt electribe");
  assert.equal(render(patchLabel({ id: "blechtribe" })), "Kartenordner blechtribe statt hacktribe");
  assert.equal(render(patchLabel({ id: "blech-sysex", builds: ["synth"] })), "BLECHTRIBE SysEx: RAM und Flash lesen");
  assert.equal(render(patchLabel({ id: "blech-sysex", builds: ["stock"] })), "BLECHTRIBE SysEx: RAM lesen und schreiben");
  assert.equal(patchLabel({ id: "someone-else", name: "Etwas Eigenes" }), "Etwas Eigenes");
});

// ---- the original of a file BLECH was copied onto by hand (restoreOriginal) ---------------------------

/** The patch `raw` made for one build: the same change, with the hash of the bytes that build has there. */
async function rawFor(vsb, builds, bytes = "e12fff1e") {
  return { ...raw(bytes), builds, changes: [{ file: FREE, bytes, expect: await sha256(vsb.subarray(FREE, FREE + 4)) }] };
}

/** A stand-in for Korg's file: our image with the run Hacktribe fills erased and some bytes of its own here and there. */
async function korgLike() {
  const korg = asStock(await makeFirmware());
  for (let i = 0; i < 64; i++) korg[0x3000 + i] = (i * 7 + 1) & 0xff;
  korg[FREE] = 0x5a;
  return korg;
}

test("the original is rebuilt from Korg's file when BLECH was put on that build, with all patches or only some", async () => {
  const korg = await korgLike();
  const patches = [{ ...splashPatch(pixels(1)), builds: ["hacktribe", "stock"] }, await rawFor(korg, ["stock"])];
  const hashes = [await sha256(korg)];
  const all = await applyPatches(korg, patches);
  assert.equal(all.ok, true, all.reasons.join(" "));
  assert.notDeepEqual(all.bytes, korg);
  const got = await restoreOriginal(all.bytes, korg, patches, { hashes });
  assert.equal(got.ok, true);
  assert.deepEqual(got.bytes, korg);
  assert.equal(got.sha256, hashes[0]);
  const some = await applyPatches(korg, [patches[1]]);
  assert.equal((await restoreOriginal(some.bytes, korg, patches, { hashes })).ok, true);
  // the patched input stays as it was
  assert.notDeepEqual(all.bytes, korg);
});

test("a result that is not a known original is not used: another file, or Hacktribe's own bytes in BLECH's places", async () => {
  const korg = await korgLike();
  const patches = [await rawFor(korg, ["stock"])];
  const hashes = [await sha256(korg)];
  const patched = (await applyPatches(korg, patches)).bytes;
  // a byte outside every patch that Korg's file does not have: the file is not made from this one
  const other = Uint8Array.from(patched);
  other[0x3010] ^= 1;
  assert.deepEqual(await restoreOriginal(other, korg, patches, { hashes }), { ok: false, why: "mismatch" });
  // Hacktribe: its own bytes where BLECH writes (an overlap, like the hooks in Hacktribe 2.02) cannot come from Korg's file
  const hack = await makeFirmware();
  hack[FREE] = 0x77;
  const both = [await rawFor(hack, ["hacktribe"]), await rawFor(korg, ["stock"])];
  const patchedHack = (await applyPatches(hack, both)).bytes;
  assert.equal(canRestore(hack), false);
  assert.deepEqual(await restoreOriginal(patchedHack, korg, both, { hashes: [await sha256(hack)] }), { ok: false, why: "mismatch" });
  // the hash list is the patcher's own by default, and none of these files is in it
  assert.deepEqual(await restoreOriginal(patched, korg, patches), { ok: false, why: "mismatch" });
  assert.equal(KNOWN_ORIGINALS.length, 4);
});

test("a file of the wrong size, or patches that do not fit Korg's file, give no original", async () => {
  const korg = await korgLike();
  const patches = [await rawFor(korg, ["stock"])];
  assert.deepEqual(await restoreOriginal(new Uint8Array(100), korg, patches), { ok: false, why: "size" });
  const patched = (await applyPatches(korg, patches)).bytes;
  const changed = Uint8Array.from(korg);
  changed[FREE] ^= 1;
  assert.deepEqual(await restoreOriginal(patched, changed, patches), { ok: false, why: "patches" });
  assert.equal(canRestore(korg), true);
});

test("korgBlueForSampler: Korg's blue file gets the Sampler head, any other file is refused", async () => {
  const { korgBlueForSampler } = await import("../src/patcher.mjs");
  const vsb = await makeFirmware();
  vsb.set([0x45, 0x32, 0], 0x10);
  vsb[0x2e] = 0x23;
  const hash = await sha256(vsb);
  const res = await korgBlueForSampler(vsb, { hash });
  assert.equal(res.ok, true);
  assert.deepEqual([...res.bytes.keys()].filter(i => res.bytes[i] !== vsb[i]), [0x12, 0x2e], "only the two head bytes change");
  assert.deepEqual([res.bytes[0x12], res.bytes[0x2e]], [0x53, 0x24]);
  assert.deepEqual(await korgBlueForSampler(vsb), { ok: false, why: "notKorgBlue" });
  assert.deepEqual(await korgBlueForSampler(vsb.subarray(0, 100), { hash }), { ok: false, why: "size" });
});

test("wizard goals: every firmware offers the targets it can reach, the blue under Hacktribe reaches BLECH alone only over the original", () => {
  const ids = (runs, hw) => goalsFor(runs, hw).map(g => (g.locked ? `${g.id}!` : g.id));
  for (const hw of ["red", "blue"]) {
    assert.deepEqual(ids("korg", hw), ["blech", "blechHt"]);
    assert.deepEqual(ids("blech", hw), ["blech", "blechHt", "original"], "the running BLECH built anew comes first, no update of the card's file");
  }
  assert.deepEqual(ids("ht", "red"), ["blech", "blechHt", "original"]);
  assert.deepEqual(ids("ht", "blue"), ["blech!", "blechHt", "original"]);
  assert.deepEqual(ids("blechHt", "red"), ["blechHt", "blech", "original"]);
  assert.deepEqual(ids("blechHt", "blue"), ["blechHt", "blech!", "original"], "BLECH + Hacktribe anew stays open on the blue, BLECH alone not");
  for (const runs of ["korg", "ht", "blech", "blechHt"]) for (const hw of ["red", "blue"]) {
    assert.ok(goalsFor(runs, hw).every(g => ["blech", "blechHt", "original"].includes(g.id)), `${runs} on the ${hw}: only goals that name the result`);
  }
  assert.equal(goalsFor("ht", "blue")[0].locked, "patcher.wiz.blech.blueHt");
  assert.deepEqual(goalsFor(null, "red"), []);
  assert.deepEqual(["korg", "ht", "blech", "blechHt", null].map(runsHacktribe), [false, true, false, true, false]);
});

test("wizard goals: the running firmware decides the card folder", () => {
  assert.equal(runningFolder("korg", "red"), "KORG/electribe sampler/System/");
  assert.equal(runningFolder("korg", "blue"), "KORG/electribe/System/");
  for (const hw of ["red", "blue"]) {
    assert.equal(runningFolder("ht", hw), "KORG/hacktribe/System/");
    assert.equal(runningFolder("blech", hw), `KORG/${BLECH_FOLDER}/System/`);
    assert.equal(runningFolder("blechHt", hw), `KORG/${BLECH_FOLDER}/System/`);
  }
});

test("wizard goals: a taken file that does not fit the goal is named", () => {
  const of = origin => ({ origin });
  assert.equal(goalMismatch("original", of("stock"), "red"), null);
  assert.equal(goalMismatch("original", of("synth"), "blue"), null);
  assert.equal(goalMismatch("original", of("stock"), "blue"), "patcher.goal.wrong.original", "the red's file is not the blue's original");
  assert.equal(goalMismatch("original", of("hacktribe"), "red"), "patcher.goal.wrong.original");
  assert.equal(goalMismatch("blech", of("hacktribe"), "red"), "patcher.goal.wrong.ht");
  assert.equal(goalMismatch("blech", of("stock"), "red"), null);
  assert.equal(goalMismatch("blechHt", of("synth"), "blue"), "patcher.goal.wrong.blue");
  assert.equal(goalMismatch("blechHt", of("stock"), "blue"), null, "Hacktribe for the blue is made from the red's file");
  assert.equal(goalMismatch("blechHt", of("hacktribe"), "red"), null);
  assert.equal(goalMismatch("original", {}, "red"), null, "no file, nothing to name");
  // the BLECH that runs, built anew: Korg's file fits it as it fits the build from the original
  for (const hw of ["red", "blue"]) assert.equal(goalMismatch("blech", of(hw === "blue" ? "synth" : "stock"), hw), null);
  for (const hw of ["red", "blue"]) assert.equal(goalMismatch("blechHt", of("stock"), hw), null);
});

test("headFor: Hacktribe for the blue keeps the Sampler head once Hacktribe runs on it", () => {
  const flow = { origin: "stock", route: "hacktribe", device: "blue" };
  assert.equal(headFor(flow), "blue");
  assert.equal(headFor(flow, "korg"), "blue");
  assert.equal(headFor(flow, "ht"), null);
  assert.equal(headFor(flow, "blechHt"), null);
  assert.equal(headFor({ ...flow, device: "red" }, "korg"), null);
});

test("flow: back to the original passes Korg's own file without patches or test", () => {
  const ready = step(newFlow(), { type: "input", input: stockInput });
  const flow = step(ready, { type: "original" });
  assert.deepEqual([flow.phase, flow.original, flow.untested, flow.report], ["passed", true, false, null]);
  assert.deepEqual(flow.steps.map(s => s.id), ["read"]);
  assert.equal(allowed(flow).download, true);
  assert.equal(step(step(ready, { type: "route", route: "hacktribe", input: stockInput }), { type: "original" }).phase, "needs-patch", "not on the Hacktribe route");
  const ht = step(newFlow(), { type: "input", input: hacktribe });
  assert.equal(step(ht, { type: "original" }), ht, "a Hacktribe file is no original");
  assert.equal(step(flow, { type: "options" }).original, false, "new options start over");
});

test("the mono recording patch shares the translated recording label", () => {
  assert.equal(render(patchLabel({ id: "blue-resampling-dsp", builds: ["synth"] })), "Resampling und Aufnahme auf der blauen Electribe");
});

// ---- the ESX-1 (docs/esx-patcher.md, "Die Seite Patcher") ----------------------------------------------------------------
// A made-up .BSS (test/helpers.mjs) with the head of Korg's OS 1.02; where a test needs Korg's file, its own hash stands in,
// as `classify` takes it (the real one is ESX_SHA256, the user's ESX0102N.BSS).
const esxBss = () => makeEsxPart("BSS", { size: 0x200000 });
const ESX_CODE = 0x150000;                     // file offset of a change, as in test/patch.test.mjs
const esxRaw = async (base, id, file, bytes) => ({
  format: "gelumpe-patch", version: 1, id, builds: ["esx"],
  changes: [{ file, bytes, expect: await sha256(base.subarray(file, file + bytes.length / 2)) }],
});
const esxInput = { kind: "esx", size: ESX_OS_SIZE, reasons: [], present: [] };

test("the ESX-1's names: SYSTEM.BSS of 2 MiB, Korg's OS 1.02 by its full hash, the set BLECH-ESX not there yet, the kill switch's file", () => {
  assert.deepEqual([ESX_SYSTEM, ESX_OS_SIZE], ["SYSTEM.BSS", 0x200000]);
  assert.match(ESX_SHA256, /^68fab1b9[0-9a-f]{56}$/);
  assert.equal(ESX_SET_URL, "data/patches/blech-esx.json");
  assert.equal(existsSync(fileURLToPath(new URL(`../${ESX_SET_URL}`, import.meta.url))), false, "no set before its first patches: the page offers only an own patch");
  // the guide names STOP/CANCEL for a copy with the bytes of this patch (site/app/patcher-esx.mjs)
  const kill = JSON.parse(readFileSync(new URL(`../${ESX_KILL_SWITCH_URL}`, import.meta.url), "utf8"));
  assert.deepEqual([kill.id, kill.builds], [KILL_SWITCH.provider, ["esx"]]);
});

test("a .BSS of the ESX-1: Korg's OS 1.02 by its hash; another OS 1.02, another size or another file of the ESX-1 is refused", async () => {
  const bss = esxBss();
  const own = await sha256(bss);
  const korg = await classify(bss, [], undefined, undefined, own);
  assert.deepEqual([korg.kind, korg.sha256, korg.present, korg.changed], ["esx", own, [], undefined]);
  const changed = await classify(bss, []);
  assert.deepEqual([changed.kind, changed.changed], ["unknown", "esx"], "not Korg's file: refused like a changed 2.02");
  assert.match(render(changed.reasons[0]), new RegExp(`OS 1\\.02 der ESX-1.*sha256 ${ESX_SHA256.slice(0, 8)}`));
  assert.equal((await classify(makeEsxPart("BSS"), [])).kind, "wrong-size");
  assert.equal((await classify(makeEsxPart("BSS", { size: 0x200100 }), [])).kind, "wrong-size", "the size of a VSB is no .BSS either");
  const bfs = await classify(makeEsxPart("BFS"), []);
  assert.deepEqual([bfs.kind, render(bfs.reasons[0])], ["unknown", "Das ist die .BFS-Datei der ESX-1. Die Patches gehen auf ihr OS, die .BSS-Datei."]);
  const old = await classify(makeEsxPart("BSS", { size: 0x200000, version: "01010000" }), []);
  assert.deepEqual([old.kind, old.changed], ["unknown", undefined], "OS 1.01 is no base at all");
  const broken = await classify(makeEsxPart("BSS", { size: 0x200000, sum: false }), []);
  assert.deepEqual([broken.kind, broken.changed], ["unknown", undefined], "a word sum other than 0 is a broken file");
});

test("a .BSS with patches of BLECH-ESX is blech or partial, but only with a set that has them: an empty one never says blech", async () => {
  const base = esxBss();
  const a = await esxRaw(base, "a", ESX_CODE, "0009000b");
  const b = await esxRaw(base, "b", ESX_CODE + 0x100, "0009");
  const e2 = { ...await esxRaw(base, "e2", ESX_CODE, "0009000b"), builds: ["hacktribe"] };
  const both = await applyPatches(base, [a, b]);
  const one = await applyPatches(base, [a]);
  assert.deepEqual([both.ok, one.ok, esxPart(both.bytes).sumOk], [true, true, true]);
  const all = await classify(both.bytes, [a, b]);
  assert.deepEqual([all.kind, all.present], ["blech", ["a", "b"]]);
  const some = await classify(one.bytes, [a, b]);
  assert.deepEqual([some.kind, some.present], ["partial", ["a"]]);
  for (const set of [[], [e2]]) {
    const none = await classify(both.bytes, set);
    assert.deepEqual([none.kind, none.changed, none.present], ["unknown", "esx", []], "without a patch of the ESX-1 in the set");
  }
});

test("flow: Korg's OS 1.02 of the ESX-1 is ready to be patched or to go back as it is, a patched or changed one is rejected", () => {
  const ready = step(newFlow(), { type: "input", input: esxInput });
  assert.deepEqual([ready.phase, ready.origin, ready.device, ready.route], ["ready", "esx", "esx", null]);
  assert.equal(render(ready.steps[0].label), "Datei erkannt: Korgs OS 1.02 der ESX-1");
  assert.equal(allowed(ready).patch, true);
  const back = step(ready, { type: "original" });
  assert.deepEqual([back.phase, back.original, back.untested, back.report], ["passed", true, false, null]);
  assert.equal(allowed(back).download, true);
  for (const input of [{ ...esxInput, kind: "blech", present: ["a"] }, { ...esxInput, kind: "partial", present: ["a"] }, { ...esxInput, kind: "unknown", changed: "esx" }]) {
    const flow = step(newFlow(), { type: "input", input });
    assert.deepEqual([flow.phase, flow.origin], ["rejected", null], input.kind);
    assert.equal(step(flow, { type: "original" }), flow, `${input.kind}: no original to go back to`);
  }
});

test("wizard goals of the ESX-1: BLECH-ESX or back to Korg's OS, both from Korg's OS 1.02 alone", () => {
  for (const runs of [null, "korg", "blech"]) assert.deepEqual(goalsFor(runs, "esx"), [{ id: "blech" }, { id: "original" }]);
  for (const goal of ["blech", "original"]) {
    assert.equal(goalMismatch(goal, { origin: "esx" }, "esx"), null);
    assert.equal(goalMismatch(goal, { origin: "stock" }, "esx"), "patcher.esx.goal.wrong", "a file of an Electribe 2");
    assert.equal(goalMismatch(goal, {}, "esx"), null, "no file, nothing to name");
  }
  assert.equal(goalMismatch("original", { origin: "esx" }, "red"), "patcher.goal.wrong.original", "the Electribe 2's goals stay as they were");
});

test("check names of the ESX-1: its own where an id means another thing, the Electribe 2's otherwise, the Electribe 2's unchanged", () => {
  const esx = id => render(checkName(id, "esx"));
  const e2 = id => render(checkName(id));
  assert.equal(esx("header"), "Kopf und Wortsumme der .BSS");
  assert.equal(esx("boot:normal"), "Start bis zur Hauptschleife");
  assert.equal(esx("boot:normal_blank"), "Start mit neuem NAND");
  assert.equal(esx("kill_switch"), "Notschalter (STOP/CANCEL beim Einschalten)");
  assert.equal(esx("killswitch:armed"), "Notschalter ohne Taste scharf");
  assert.equal(esx("dsp_boot_once"), e2("dsp_boot_once"), "the same meaning, the same name");
  assert.equal(esx("start_mode:ND VerUp"), "Startmodus");
  assert.deepEqual(["header", "boot:normal", "boot:normal_blank", "kill_switch", "dsp:start_reaches_the_dsp"].map(e2),
    ["Kopf der VSB", "Start bis zum Hauptbildschirm", "Start mit leerem Flash", "Notschalter (EXIT beim Einschalten)", "Start erreicht den DSP (Effekte geladen, kein Part aus)"]);
  assert.equal(e2("killswitch:armed"), "killswitch:armed", "the Electribe 2's check has no such case");
  // every id of tools/esx/emu/check.py (CORE, the start modes, the start phase), dsp_cases.py and kill_switch_cases.py that
  // the page can get: it never asks for single case modules, so never for "partial", which neither device's page names
  const ids = ["header", "boot:normal", "boot:normal_blank", "kill_switch", "dsp_boot_once", "start_phase", "start_phase_exceptions",
    "dsp:start_reaches_the_dsp", "dsp:transfers_are_well_formed", "killswitch:armed", "killswitch:held", "killswitch:release",
    "killswitch:next_start", "quick", "verified"];
  for (const id of ids) assert.notEqual(esx(id), id, id);
});

test("a copy of the ESX-1 that passed before is not checked again: the list holds the hashes of the whole upload, BFS, BSS and BDS", async () => {
  const files = { BFS: { bytes: makeEsxPart("BFS") }, BSS: { bytes: esxBss() }, BDS: { bytes: makeEsxPart("BDS") } };
  const input = esxUpload(files);
  const copy = Uint8Array.from(files.BSS.bytes);
  copy[ESX_CODE] ^= 1;
  const output = esxUpload({ ...files, BSS: { bytes: copy } });
  assert.equal(input.length, 1024 + 0x200000 + 1024);
  assert.deepEqual(output.subarray(1024, 1024 + 0x200000), copy, "the .BSS sits between the .BFS and the .BDS");
  const list = { format: "gelumpe-verified", version: 1, results: [{ input: await sha256(input), output: await sha256(output), set: "blech-esx", checks: 23, date: "2026-12-06" }] };
  const report = await verifiedReport(input, output, list);
  assert.deepEqual([report.ok, report.checks.map(c => c.id)], [true, ["verified"]]);
  assert.match(render(report.checks[0].detail), /23 Prüfungen/);
  assert.equal(await verifiedReport(files.BSS.bytes, copy, list), null, "the .BSS alone is not the upload");
  const other = esxUpload({ ...files, BDS: { bytes: makeEsxPart("BDS", { version: "01010000" }) } });
  assert.equal(await verifiedReport(other, output, list), null, "another DSP program is another check");
  assert.equal(await verifiedReport(input, output, list, "esx"), null, "an ESX-1 entry has no hardware field");
});
