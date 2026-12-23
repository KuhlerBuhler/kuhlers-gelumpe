import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { run as exec, slots } from "./support/spawn.mjs";
import { existsSync, readFileSync, mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { applyPatches, selectFor, PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { CHAINS } from "../data/hooks.mjs";
import { identify } from "../src/firmware.mjs";

// Blechy at switch-off (docs/messungen/2026-10-15-blechy-power-off.md): Blechy waves, then the picture goes out like a tube, instead of the firmware's box.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const PATCH = read("data/patches/power-off.json");
const SET = read("data/patches/blech.json");
const CODE = 0x1a5900;               // file offset of 0xC01A5800
const CODE_END = 0x1a5cf0;           // 0xC01A5BF0, the word that says the sequence runs
const FRAME = 0x1a4d00;              // 0xC01A4C00, the picture
const FRAME_END = 0x1a5100;          // 0xC01A5000, where MFX 2 starts
const WAIT_CALL = 0x38b74;           // file offset of 0xC0038A74, the call of the wait function in the power-off handler

const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1";
const vsb = process.env.E2_VSB;
const stock = process.env.E2_STOCK_VSB;
const flash = (process.env.E2_FLASH || "").split(delimiter).filter(Boolean);
const dir = fileURLToPath(new URL("../tools/", import.meta.url));
const venv = fileURLToPath(new URL(process.platform === "win32" ? "../tools/emu/.venv/Scripts/python.exe" : "../tools/emu/.venv/bin/python", import.meta.url));
const python = () => process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
const skip = !vsb ? "E2_VSB not set" : false;
const skipEmu = skip || (!local ? "emulation only runs in test:local or test:emu" : false);
const flashArgs = flash.length ? ["--flash", ...flash] : [];

test("the power-off patch has the v1 format, says what it replaces, copies nothing and runs only the flash write counter at start", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.version, 1);
  assert.equal(PATCH.id, "power-off");
  assert.deepEqual(PATCH.builds, ["hacktribe", "stock"]);
  for (const change of PATCH.changes) {
    assert.match(change.expect, /^[0-9a-f]{64}$/, `${change.note}: expect`);
    assert.ok(change.note);
    assert.equal(change.copy, undefined, "nothing of the firmware is copied");
  }
  assert.deepEqual(PATCH.startPhase.map(s => s.file), [0x29bb8, 0x1a4bf4], "the power-off handler is not in the start phase, only the flash write hook and its counter are");
  for (const span of PATCH.startPhase) assert.ok(span.length > 0 && span.why);
});

test("it is our code, our picture and one hooked word: a branch with link into the code, in a free run clear of the other patches", () => {
  assert.equal(PATCH.changes.length, 3 + 1 + 1 + EMERGENCY_SITES.length);
  const [code, frame, hook] = PATCH.changes;
  const n = fromHex(code.bytes).length;
  assert.equal(code.file, CODE);
  assert.ok(code.file + n <= CODE_END, `${n} bytes of code`);
  assert.equal(frame.file, FRAME);
  assert.equal(fromHex(frame.bytes).length, 1024, "a whole display");
  assert.ok(frame.file + 1024 <= FRAME_END);
  assert.ok(fromHex(frame.bytes).some(b => b), "the picture is not blank");
  assert.equal(hook.file, WAIT_CALL);
  const word = Buffer.from(fromHex(hook.bytes)).readUInt32LE(0);
  assert.equal(word >>> 24, 0xeb, "branch with link");
  const target = 0xc0038a74 + 8 + (((word & 0xffffff) << 8) >> 8) * 4;
  assert.ok(target >= 0xc01a5800 && target < 0xc01a5800 + n, "the call goes into our code");
  for (const build of ["hacktribe", "stock"]) {
    const selected = selectFor(SET.patches.map(read), build);
    assert.deepEqual(selected.reasons, [], build);
    const spans = selected.patches.flatMap(patch => patch.changes ?? []).filter(c => c.file >= 0x1a0000 && c.file < 0x200100).map(c => [c.file, c.file + (c.bytes ? c.bytes.length / 2 : c.copy.length)]).sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < spans.length; i++) assert.ok(spans[i][0] >= spans[i - 1][1], `${build}: 0x${spans[i][0].toString(16)} overlaps the span before it`);
  }
});

test("the hook is declared on its own chain and the chain knows the site", () => {
  assert.equal(PATCH.hooks.length, 1 + EMERGENCY_SITES.length);
  assert.equal(PATCH.hooks[0].site, "0xC0038A74");
  assert.equal(PATCH.hooks[0].chain, "power-off");
  assert.equal(PATCH.hooks[0].swallow, false);
  assert.deepEqual(CHAINS["power-off"].flatMap(stage => stage.sites), [0xc0038a74]);
});

// The emergency exit: the power key held 8 s while CommandTask runs a command and the card driver waits on a card that
// does not answer (docs/hintergrund/skript-laufzeit.md, "Ein/Aus-Taste während eines Kartenvorgangs").
const EMERGENCY = 0xc01a4a00;           // its code, free behind the loading bar's pictures (they end at 0xC01A4A00)
const EMERGENCY_END = 0xc01a4bf0;       // its 16 bytes of RAM follow, up to the power-off picture at 0xC01A4C00
const EMERGENCY_RAM = 0xc01a4bf0;
const SYNTH = read("data/patches/power-off-synth.json");
// [Sampler site, synth site, the original word's kind, chain]: the compare after CommandTask's busy byte in PeriodicTask's power
// key count, the two calls of the card driver's data wait, the two of its DATDNE wait, and the first word of the flash write
const EMERGENCY_SITES = [
  [0xc0028d08, 0xc002617c, "instruction", "power-key"],
  [0xc001c1e4, 0xc0017b0c, "call", "card-wait"],
  [0xc001c370, 0xc0017c98, "call", "card-wait"],
  [0xc001c274, 0xc0017b9c, "call", "card-wait"],
  [0xc001c400, 0xc0017d28, "call", "card-wait"],
  [0xc0029ab8, 0xc0026e24, "instruction", "flash-write"],
];
const fileOf = addr => addr - 0xc0000000 + 0x100;
const branchTarget = (site, word) => site + 8 + (((word & 0xffffff) << 8) >> 8) * 4;

// The user's own animation: the player in the free run behind the loading animation, the file and its picture in that patch's RAM
const PLAY = 0xc01de000;
const PLAY_END = 0xc01de200;

for (const [name, patch, owner] of [["red and Hacktribe", PATCH, "load-bar"], ["blue", SYNTH, "load-bar-synth"]]) {
  test(`the user's own animation (${name}): its code in the free run, the loading animation's RAM shared with that patch`, () => {
    const code = patch.changes.find(c => c.file === fileOf(PLAY));
    assert.ok(code, "a code change at 0xC01DE000");
    const n = fromHex(code.bytes).length;
    assert.ok(PLAY + n <= PLAY_END, `${n} bytes of code, room for ${PLAY_END - PLAY}`);
    const shares = patch.shares.map(({ at, length, with: other }) => [at, length, other]);
    assert.deepEqual(shares, [["0xC01A6000", 0x4000, owner], ["0xC01ACC00", 1024, owner]]);
    const animation = read(`data/patches/${owner}.json`).ram;
    for (const [at, length] of shares) {
      const from = parseInt(at, 16);
      assert.ok(animation.some(r => parseInt(r.at, 16) <= from && from + length <= parseInt(r.at, 16) + r.length), `${at} lies in the RAM of ${owner}`);
    }
  });
}

for (const [name, patch, column] of [["red and Hacktribe", PATCH, 0], ["blue", SYNTH, 1]]) {
  test(`the emergency exit (${name}): its code in the free run, its RAM declared, every site a branch into it`, () => {
    const code = patch.changes.find(c => c.file === fileOf(EMERGENCY));
    assert.ok(code, "a code change at 0xC01A4A00");
    const n = fromHex(code.bytes).length;
    assert.ok(EMERGENCY + n <= EMERGENCY_END, `${n} bytes of code, room for ${EMERGENCY_END - EMERGENCY}`);
    assert.ok(patch.ram.some(r => parseInt(r.at, 16) === EMERGENCY_RAM && r.length === 16), "16 bytes of RAM at 0xC01A4BF0");
    for (const row of EMERGENCY_SITES) {
      const site = row[column];
      const change = patch.changes.find(c => c.file === fileOf(site));
      assert.ok(change, `a change at 0x${site.toString(16)}`);
      assert.match(change.expect, /^[0-9a-f]{64}$/);
      const word = Buffer.from(fromHex(change.bytes)).readUInt32LE(0);
      const link = row[2] === "instruction" && row[3] === "flash-write" ? 0xea : 0xeb;
      assert.equal(word >>> 24, link, `0x${site.toString(16)}: ${link === 0xea ? "a branch" : "a branch with link"}`);
      const target = branchTarget(site, word);
      assert.ok(target >= EMERGENCY && target < EMERGENCY + n, `0x${site.toString(16)} goes into the emergency code`);
      const hook = patch.hooks.find(h => parseInt(h.site, 16) === site);
      assert.ok(hook, `a hook at 0x${site.toString(16)}`);
      assert.equal(hook.kind, row[2]);
      assert.equal(hook.chain, row[3]);
      assert.equal(hook.swallow, false);
      assert.ok(CHAINS[row[3]].flatMap(stage => stage.sites).includes(row[0]), `the chain ${row[3]} knows 0x${row[0].toString(16)}`);
    }
  });
}

test("the BLECH set lists it after the theme", () => {
  assert.ok(SET.patches.indexOf("data/patches/power-off.json") > SET.patches.indexOf("data/patches/blech-theme.json"));
});

test("the assembler and the patch builder agree with the committed patch", { skip }, () => {
  const run = spawnSync(python(), [join(dir, "patch/power_off.py"), "--vsb", vsb], { encoding: "utf8", timeout: 60_000 });
  assert.ifError(run.error);
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(JSON.parse(run.stdout), PATCH, "rebuild with tools/patch/power_off.py --vsb SYSTEM.VSB --out data/patches/power-off.json");
});

test("applied to the own firmware it changes only what it names and goes with the whole BLECH set", { skip }, async () => {
  const original = new Uint8Array(readFileSync(vsb));
  const res = await applyPatches(original, [PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal((await identify(res.bytes)).known, true);
  const named = PATCH.changes.map(c => [c.file, c.bytes.length / 2]);
  for (let i = 0; i < original.length; i++) {
    if (original[i] !== res.bytes[i]) assert.ok(named.some(([at, n]) => i >= at && i < at + n), `0x${i.toString(16)} changed without being named`);
  }
  assert.equal(res.allowCode.length, PATCH.startPhase.length, "only the declared flash write counter runs at start");
  const whole = await applyPatches(original, SET.patches.map(read));
  assert.equal(whole.ok, true, whole.reasons.join(" "));
  assert.ok(whole.spans.some(s => s.patch === "power-off"));
});

test("applied to Korg's own firmware (E2_STOCK_VSB) it goes in as well, with the hooked word where it is on Hacktribe", { skip: stock ? false : "E2_STOCK_VSB not set" }, async () => {
  const original = new Uint8Array(readFileSync(stock));
  const res = await applyPatches(original, [PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(Buffer.from(res.bytes).readUInt32LE(WAIT_CALL) >>> 24, 0xeb);
});

describe("the power-off picture in the emulator", { concurrency: slots }, () => {
  test("emulate:2026-10-15/blechy-power-off, picture, kill switch and an unchanged save on Hacktribe", { skip: skipEmu }, async () => {
    const patched = await patchedCopy(vsb);
    try {
      const report = await cases(patched.path);
      for (const id of ["picture_shown", "stock_shows_the_box", "switch_off_time", "save_identical", "save_identical_after_edit", "picture_shown_after_edit", "exit_held_is_stock", "mains_power_ignores_the_key",
        "emergency_normal_timing_unchanged", "emergency_short_press_ignored", "emergency_stock_ignores_the_key", "emergency_off_at_8s_no_response",
        "emergency_off_at_8s_read_timeout", "emergency_off_at_8s_busy", "emergency_guards_hold_back", "emergency_flash_write_not_cut"]) {
        assert.ok(report.checks.some(c => c.id === `power_off:${id}`), id);
      }
    } finally {
      patched.remove();
    }
  });

  test("emulate:2026-10-15/blechy-power-off, the same on Korg's own firmware", { skip: skipEmu || (stock ? false : "E2_STOCK_VSB not set") }, async () => {
    const patched = await patchedCopy(stock);
    try {
      const report = await cases(patched.path);
      assert.equal(report.checks.length, 9 + 8, "the nine of the picture and the eight of the emergency exit");
    } finally {
      patched.remove();
    }
  });
});

async function cases(path) {
  const run = await exec(python(), [join(dir, "emu/power_off_cases.py"), "cases", "--patched", path, ...flashArgs], { timeout: 600_000, maxBuffer: 4 * 1024 * 1024 });
  assert.ifError(run.error);
  const report = JSON.parse(run.stdout);
  assert.deepEqual(report.checks.filter(c => !c.ok), []);
  assert.equal(run.status, 0);
  return report;
}

function patchedCopy(source) {
  const original = new Uint8Array(readFileSync(source));
  const directory = mkdtempSync(join(tmpdir(), "gelumpe-power-off-"));
  const path = join(directory, "SYSTEM.VSB");
  return applyPatches(original, SET.patches.map(read)).then(res => {
    assert.equal(res.ok, true, res.reasons.join(" "));
    writeFileSync(path, res.bytes);
    return { path, remove: () => rmSync(directory, { recursive: true, force: true }) };
  });
}
