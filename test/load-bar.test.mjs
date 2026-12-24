import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { run as exec, slots } from "./support/spawn.mjs";
import { existsSync, readFileSync, mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { applyPatches, PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { checkHooks } from "../src/hooks.mjs";
import { identify } from "../src/firmware.mjs";

// The loading animation (docs/ideen/41-startbild-ausbauen.md, tools/art/loading).
import "./support/runtime.mjs";

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const PATCH = read("../data/patches/load-bar.json");
const SPLASH_DATA = read("../assets/blechy/splash.json");
const OTHERS = ["splash-editor", "mfx-switch", "pattern-switch", "script-runtime", "blechtribe", "blech-theme"].map(id => read(`../data/patches/${id}.json`));
const CODE = 0x181100;               // file offset of 0xC0181000
const CODE_END = 0x181b50;           // 0xC0181A50, where egg-sample's code begins
const LOOK = 0x183a00;               // file offset of 0xC0183900: the rest of the look's code
const LOOK_END = 0x184100;           // 0xC0184000
const CARD = 0x1a3e00;               // file offset of 0xC01A3D00: the card pictures
const DEFAULT = 0x1aa100;            // file offset of 0xC01AA000: assets/blechy/loading.blla, the default animation
const DEFAULT_BYTES = readFileSync(new URL("../assets/blechy/loading.blla", import.meta.url));
const ANIM = 0x1ac000;               // file offset of 0xC01ABF00: the animation's code
const ANIM_END = 0x1ac900;           // 0xC01AC800, where its state begins
const MEDIA = 0x1ad100;              // file offset of 0xC01AD000: media_load, media_get, media_set (Media/loading.blla on the card)
const MEDIA_END = 0x1ad300;          // 0xC01AD200, egg-sample's entry
const BAR = 0x1d8100;                // file offset of 0xC01D8000: the frames, the clock and the load from the flash, every build
const BAR_END = 0x1d8900;            // 0xC01D8800
// the replaced words: the stat call, the loader's text update, the parser's two PCM reads, the loader call, the frame
// function's flush, the display send's page compare, the MIDI task's step for a received message, the start's load from the flash, the two inits and the two steps of its bar
const WORDS = [[0x2af60, 0xeb, 0xc002ae60], [0x367d4, 0xeb, 0xc00366d4], [0x363fc, 0xeb, 0xc00362fc], [0x3645c, 0xeb, 0xc003635c],
  [0x38e60, 0xeb, 0xc0038d60], [0x8380c, 0xea, 0xc008370c], [0x16184, 0xeb, 0xc0016084], [0x2b38c, 0xea, 0xc002b28c],
  [0x2af90, 0xeb, 0xc002ae90],
  [0x4d9b4, 0xeb, 0xc004d8b4], [0x4ddd0, 0xeb, 0xc004dcd0], [0x4d91c, 0xeb, 0xc004d81c], [0x4da28, 0xeb, 0xc004d928]];
const SYNTH = read("../data/patches/load-bar-synth.json");
// the blue's words: the start's load from the flash, the two inits and the two steps of its bar, the frame function's flush, the MIDI task's step, the user interface task's first call
const SYNTH_WORDS = [[0x28180, 0xeb, 0xc0028080], [0x46fa0, 0xeb, 0xc0046ea0], [0x47394, 0xeb, 0xc0047294], [0x46f10, 0xeb, 0xc0046e10],
  [0x46ffc, 0xeb, 0xc0046efc], [0x73e10, 0xea, 0xc0073d10], [0x284f8, 0xea, 0xc00283f8],
  [0x283e0, 0xeb, 0xc00282e0]];
const target = (address, word) => address + 8 + (((word & 0xffffff) << 8) >> 8) * 4;

const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1";
const vsb = process.env.E2_VSB;
const flash = (process.env.E2_FLASH || "").split(delimiter).filter(Boolean);
const dir = fileURLToPath(new URL("../tools/", import.meta.url));
const venv = fileURLToPath(new URL(process.platform === "win32" ? "../tools/emu/.venv/Scripts/python.exe" : "../tools/emu/.venv/bin/python", import.meta.url));
const python = () => process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
const skip = !vsb ? "E2_VSB not set" : false;
const skipEmu = skip || (!local ? "emulation only runs in test:local or test:emu" : false);
const flashArgs = flash.length ? ["--flash", ...flash] : [];

test("the loading bar has the v1 format, says what it replaces and names what runs at start", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.version, 1);
  assert.equal(PATCH.id, "load-bar");
  for (const change of PATCH.changes) {
    assert.match(change.expect, /^[0-9a-f]{64}$/, `${change.note}: expect`);
    assert.ok(change.note);
    assert.equal(change.copy, undefined, "nothing of the firmware is copied");
  }
  assert.equal(PATCH.startPhase.length, 18);
  for (const span of PATCH.startPhase) {
    assert.ok(span.why.length > 20);
    assert.ok(PATCH.changes.some(c => span.file >= c.file && span.file + span.length <= c.file + c.bytes.length / 2), `0x${span.file.toString(16)} is not written by the patch`);
  }
});

test("it is our code in five places, the default animation, the card picture and thirteen replaced words, each a branch into the code, and every hook is declared", () => {
  assert.equal(PATCH.changes.length, 8 + WORDS.length);
  const [code, anim, card, look, animCode, media, ...rest] = PATCH.changes;
  const bar = rest.find(c => c.file === BAR);
  const restored = rest.find(c => c.file === 0x2af64);
  assert.equal(restored.bytes, "0040a0e1", "mov r4, r0, the firmware's own instruction where BLECH up to 1.4.11 had a hook");
  const words = rest.filter(c => c !== bar && c !== restored);
  const b = fromHex(bar.bytes).length;
  assert.ok(bar.file + b <= BAR_END, `the bar section, ${b} bytes`);
  const n = fromHex(code.bytes).length, m = fromHex(animCode.bytes).length;
  assert.ok(code.file === CODE && code.file + n <= CODE_END, `${n} bytes`);
  assert.ok(look.file === LOOK && look.file + fromHex(look.bytes).length <= LOOK_END, "the look's code");
  assert.ok(animCode.file === ANIM && animCode.file + m <= ANIM_END, `the animation's code, ${m} bytes`);
  assert.ok(media.file === MEDIA && media.file + fromHex(media.bytes).length <= MEDIA_END, "the card reader's code");
  assert.equal(anim.file, DEFAULT);
  assert.deepEqual(Buffer.from(fromHex(anim.bytes)), DEFAULT_BYTES, "assets/blechy/loading.blla as it is");
  assert.equal(card.file, CARD, "the card pictures where the old pictures were");
  const runs = fromHex(card.bytes);
  let size = 0;
  for (let i = 0; i < runs.length; i += 2) size += runs[i];
  assert.equal(size, 2048, "the two card pictures' runs fill a frame each");
  for (const [i, [file, opcode, address]] of WORDS.entries()) {
    assert.equal(words[i].file, file);
    const word = Buffer.from(fromHex(words[i].bytes)).readUInt32LE(0);
    assert.equal(word >>> 24, opcode, `0x${address.toString(16)} branches${opcode === 0xeb ? " and links" : ""}`);
    const to = target(address, word);
    assert.ok((to >= 0xc0181000 && to < 0xc0181000 + n) || (to >= 0xc01abf00 && to < 0xc01abf00 + m) || (to >= 0xc01d8000 && to < 0xc01d8000 + b), `0x${address.toString(16)} goes into our code`);
  }
  assert.deepEqual(PATCH.hooks.map(h => h.site).sort(), WORDS.map(([, , a]) => `0x${a.toString(16).toUpperCase()}`).sort());
  const res = checkHooks([PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
});

test("the blue's file shares the code and the places, branches its seven words into it and declares every hook", () => {
  assert.equal(SYNTH.format, PATCH_FORMAT);
  assert.equal(SYNTH.id, "load-bar-synth");
  assert.deepEqual(SYNTH.builds, ["synth"]);
  const [anim, animCode, media, bar, ...words] = SYNTH.changes;
  assert.deepEqual(Buffer.from(fromHex(anim.bytes)), DEFAULT_BYTES, "assets/blechy/loading.blla as it is");
  assert.deepEqual([anim.file, animCode.file, media.file, bar.file], [DEFAULT, ANIM, MEDIA, BAR]);
  assert.ok(bar.file + fromHex(bar.bytes).length <= BAR_END);
  assert.equal(words.length, SYNTH_WORDS.length);
  for (const [i, [file, opcode, address]] of SYNTH_WORDS.entries()) {
    assert.equal(words[i].file, file);
    const word = Buffer.from(fromHex(words[i].bytes)).readUInt32LE(0);
    assert.equal(word >>> 24, opcode);
    const to = target(address, word);
    assert.ok(to >= 0xc01d8000 && to < 0xc01d8000 + fromHex(bar.bytes).length, `0x${address.toString(16)} goes into the bar section`);
  }
  assert.equal(SYNTH.startPhase.length, 11);
  const blue = read("../data/patches/blech-synth.json").patches;
  assert.ok(blue.indexOf("data/patches/load-bar-synth.json") < blue.indexOf("data/patches/user-samples-synth.json"), "in the blue's set, before the user samples");
});

test("it sits clear of every other patch of the set and is accepted with all of them", async () => {
  const spans = [...OTHERS, PATCH].flatMap(p => (p.changes ?? []).map(c => [c.file, c.file + (c.bytes ? c.bytes.length / 2 : c.copy.length), p.id])).sort((a, b) => a[0] - b[0]);
  for (let i = 1; i < spans.length; i++) assert.ok(spans[i][0] >= spans[i - 1][1], `${spans[i - 1][2]} and ${spans[i][2]} overlap`);
  const res = checkHooks([...OTHERS, PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
});

test("the assembler and the patch builder agree with the committed patch", { skip }, () => {
  const run = spawnSync(python(), [join(dir, "patch/load_bar.py"), "--vsb", vsb], { encoding: "utf8", timeout: 60_000 });
  assert.ifError(run.error);
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(JSON.parse(run.stdout), PATCH, "rebuild with tools/patch/load_bar.py --vsb SYSTEM.VSB --out data/patches/load-bar.json");
});

test("applied to the own firmware it changes only what it names, alone and with the other patches", { skip }, async () => {
  const original = new Uint8Array(readFileSync(vsb));
  const res = await applyPatches(original, [PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal((await identify(res.bytes)).known, true);
  const named = PATCH.changes.map(c => [c.file, c.bytes.length / 2]);
  for (let i = 0; i < original.length; i++) {
    if (original[i] !== res.bytes[i]) assert.ok(named.some(([at, n]) => i >= at && i < at + n), `0x${i.toString(16)} changed without being named`);
  }
  assert.equal(res.allowCode.length, 18, "the spans the patch asks to run at start");
  const all = await applyPatches(original, [...OTHERS, PATCH, SPLASH_DATA]);
  assert.equal(all.ok, true, all.reasons.join(" "));
});

// The cases expect the BLECH set around the overlay, as the release check runs them: DISPLAY INVERT comes from the BLECH menu, and
// after a card error the main screen only comes once the rest of the set has started (alone, the overlay ends with it at once).
const SET = read("../data/patches/blech.json").patches.map(p => read(`../${p}`));
describe("the loading bar in the emulator", { concurrency: slots }, () => {
  test("emulate:2026-10-15/ladebalken, the animation, the percent, the finale, the stock cases and the rescue paths", { skip: skipEmu }, async () => {
    const patched = await patchedCopy(SET);
    try {
      const run = await exec(python(), [join(dir, "emu/loadbar_cases.py"), "cases", "--patched", patched.path, ...flashArgs], { timeout: 1_800_000, maxBuffer: 4 * 1024 * 1024 });
      assert.ifError(run.error);
      const report = JSON.parse(run.stdout);
      assert.deepEqual(report.filter(c => !c.ok), []);
      for (const id of ["overlay_frames_are_the_animation", "percent_counts_up", "finale_from_95", "at_most_20_pictures_a_second", "display_stays_dark",
        "loader_is_no_slower", "main_screen_is_clean", "no_card_is_stock", "exit_held_is_stock", "no_sample_file_is_stock", "panel_update_untouched",
        "start_mode_1_untouched", "own_image_then_the_animation", "look_main_screen", "percent_never_above_the_read", "percent_size_is_the_file",
        "smooth_no_jump", "smooth_never_above_the_read", "smooth_finale_from_95", "custom_at_the_limit", "custom_wrong_magic_shows_the_default",
        "custom_run_past_1023_shows_the_default", "custom_list_cut_off_shows_the_default", "custom_loop_while_waiting"]) {
        assert.ok(report.some(c => c.id === `loadbar:${id}`), id);
      }
      assert.equal(run.status, 0);
    } finally {
      patched.remove();
    }
  });

  test("emulate:2026-10-15/ladebalken, the export check passes with the start spans the patch names", { skip: skipEmu }, async () => {
    const patched = await patchedCopy(SET);
    try {
      const args = ["--base", vsb, "--patched", patched.path, ...flashArgs, ...patched.allow.flatMap(([at, n]) => ["--allow", `0x${at.toString(16)}:${n}`]), ...patched.allowCode.flatMap(([at, n]) => ["--allow-code", `0x${at.toString(16)}:${n}`])];
      const run = await exec(python(), [join(dir, "emu/check.py"), ...args], { timeout: 3_600_000, maxBuffer: 8 * 1024 * 1024 });
      assert.ifError(run.error);
      const report = JSON.parse(run.stdout);
      assert.deepEqual(report.checks.filter(c => !c.ok), []);
      assert.ok(report.checks.some(c => c.id === "loadbar:overlay_frames_are_the_animation"), "the patch's own cases ran");
      assert.equal(run.status, 0);
      const bare = await exec(python(), [join(dir, "emu/check.py"), "--base", vsb, "--patched", patched.path, ...flashArgs, ...patched.allow.flatMap(([at, n]) => ["--allow", `0x${at.toString(16)}:${n}`])], { timeout: 3_600_000, maxBuffer: 8 * 1024 * 1024 });
      assert.equal(bare.status, 1, "without the spans the hooks are changes in the start code");
    } finally {
      patched.remove();
    }
  });
});

function patchedCopy(patches) {
  const original = new Uint8Array(readFileSync(vsb));
  const directory = mkdtempSync(join(tmpdir(), "gelumpe-loadbar-"));
  const path = join(directory, "SYSTEM.VSB");
  return applyPatches(original, patches).then(res => {
    assert.equal(res.ok, true, res.reasons.join(" "));
    writeFileSync(path, res.bytes);
    return { path, allow: res.allow, allowCode: res.allowCode, remove: () => rmSync(directory, { recursive: true, force: true }) };
  });
}
