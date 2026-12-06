import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { PATCH_FORMAT, applyPatches, fromHex } from "../src/patch.mjs";
import { checkHooks } from "../src/hooks.mjs";
import { checkRam, checkRamPlacement } from "../src/ramspans.mjs";
import { esxPart } from "../src/firmware.mjs";
import { CHAINS, KILL_SWITCH } from "../data/hooks-esx.mjs";
import * as ESX from "../data/patch-ram-esx.mjs";
import { emuPython } from "./support/emu.mjs";

// The kill switch of the ESX-1 (tools/esx/patch/kill_switch.py, docs/esx-patcher.md "Notschalter"): STOP/CANCEL held at
// power-on stops every hook, the provider writes the kill word at the key init, the other patches ask it.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const PATCH = read("data/patches/kill-switch-esx.json");
const RAM = file => file - 0x20 + 0x0C080000;
const POOL_WORD = 0x0C0CB69C;
const CODE = 0x0C1AA400;

test("the kill switch has the v1 format, the ESX-1's build and copies nothing of the firmware", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.version, 1);
  assert.equal(PATCH.id, KILL_SWITCH.provider);
  assert.deepEqual(PATCH.builds, ["esx"]);
  for (const change of PATCH.changes) {
    assert.match(change.expect, /^[0-9a-f]{64}$/);
    assert.equal(change.copy, undefined);
  }
  assert.deepEqual(PATCH.ram.map(r => [Number(r.at), r.length]), [[KILL_SWITCH.word, 4]], "the kill word is its only RAM");
});

test("the pool word of the key init calls its code, which lies in the measured free run with its word behind it", () => {
  const [code, pool] = PATCH.changes;
  assert.equal(RAM(pool.file), POOL_WORD);
  assert.equal(Buffer.from(fromHex(pool.bytes)).readUInt32BE(0), CODE, "big endian, the address of ks_init");
  assert.equal(RAM(code.file), CODE);
  const end = CODE + fromHex(code.bytes).length;
  assert.ok(end <= KILL_SWITCH.word, "the code leaves the kill word alone");
  const run = ESX.FREE_RUNS.find(r => r.start <= CODE && KILL_SWITCH.word + 4 <= r.end);
  assert.ok(run, "code and word lie in one free run");
  assert.deepEqual(checkRamPlacement([PATCH], { free: [...ESX.FREE_RUNS, ...ESX.HIGH_RUNS], regions: ESX.REGIONS, window: ESX.WINDOW, image: ESX.IMAGE }), []);
  assert.deepEqual(checkRam([PATCH]), []);
  assert.ok(Buffer.from(fromHex(code.bytes)).includes(Buffer.from(KILL_SWITCH.armed.toString(16).padStart(8, "0"), "hex")), "its literals hold ARMED");
});

test("its hook is the register's key init, after the original, swallowing nothing, and the start phase names both spans", () => {
  assert.deepEqual(PATCH.hooks.map(h => [Number(h.site), h.kind, h.chain, h.position, h.swallow]), [[POOL_WORD, "literal", "start", "after", false]]);
  assert.deepEqual(CHAINS.start.find(s => s.id === "key-init").sites, [POOL_WORD]);
  const res = checkHooks([PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual(PATCH.startPhase.map(s => [RAM(s.file), s.length]), [[POOL_WORD, 4], [CODE, fromHex(PATCH.changes[0].bytes).length]]);
  for (const span of PATCH.startPhase) assert.match(span.why, /\S/);
  assert.deepEqual(KILL_SWITCH.key, { row: 9, column: 3, name: "STOP/CANCEL" });
  const builder = readFileSync(new URL("../tools/esx/patch/kill_switch.py", import.meta.url), "utf8");
  assert.match(builder, new RegExp(`^KILL_KEY = \\(${KILL_SWITCH.key.row}, ${KILL_SWITCH.key.column}\\)`, "m"), "the builder's key is the table's");
  assert.match(builder, new RegExp(`^ARMED = 0x${KILL_SWITCH.armed.toString(16).toUpperCase()}\\b`, "m"));
  assert.match(builder, new RegExp(`^PROVIDER = "${KILL_SWITCH.provider}"`, "m"));
});

test("no patch of the ESX-1 hooks without asking the kill word", () => {
  const esx = readdirSync(new URL("../data/patches/", import.meta.url)).filter(f => f.endsWith("-esx.json")).map(f => read(`data/patches/${f}`));
  for (const patch of esx.filter(p => p.hooks?.length && p.id !== KILL_SWITCH.provider)) {
    assert.ok(patch.shares?.some(s => s.with === KILL_SWITCH.provider && Number(s.at) === KILL_SWITCH.word), patch.id);
  }
  assert.equal(checkHooks(esx).ok, true);
});

const FW = process.env.ESX_FW_DIR;
const bssOf = dir => readdirSync(dir).find(f => /\.bss$/i.test(f));

test("on your own .BSS the kill switch applies with the word sum at 0", { skip: FW ? false : "set ESX_FW_DIR" }, async () => {
  const bss = new Uint8Array(readFileSync(join(FW, bssOf(FW))));
  const res = await applyPatches(bss, [PATCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(esxPart(res.bytes).sumOk, true);
  assert.deepEqual(res.spans.map(s => s.patch), ["kill-switch", "kill-switch", "word-sum"]);
  assert.deepEqual(res.allowCode, PATCH.startPhase.map(s => [s.file, s.length]));
});

test("check.py passes your own .BSS with the kill switch, and STOP/CANCEL at power-on keeps its word off", { skip: FW && process.env.ESX_EMU_REQUIRED === "1" ? false : "set ESX_FW_DIR and ESX_EMU_REQUIRED=1", timeout: 3_600_000 }, async () => {
  const bss = new Uint8Array(readFileSync(join(FW, bssOf(FW))));
  const res = await applyPatches(bss, [PATCH]);
  const dir = mkdtempSync(join(tmpdir(), "gelumpe-kill-switch-"));
  try {
    const patched = join(dir, "NEU.BSS");
    writeFileSync(patched, res.bytes);
    const allow = res.allowCode.flatMap(([at, n]) => ["--allow-code", `0x${at.toString(16)}:${n}`]);
    const run = spawnSync(emuPython(), [fileURLToPath(new URL("../tools/esx/emu/check.py", import.meta.url)), "--base", join(FW, bssOf(FW)),
      "--patched", patched, "--fw-dir", FW, ...allow, "--cases", "kill_switch_cases"],
    { encoding: "utf8", maxBuffer: 1 << 26, env: { ...process.env, GELUMPE_CACHE_DIR: process.env.GELUMPE_CACHE_DIR ?? join(dir, "cache") } });
    const result = JSON.parse(run.stdout);
    assert.deepEqual(result.checks.filter(c => !c.ok), [], run.stderr.slice(-2000));
    const ids = result.checks.map(c => c.id);
    for (const id of ["header", "boot:normal", "kill_switch", "dsp_boot_once", "start_phase", "killswitch:armed", "killswitch:held", "killswitch:release", "killswitch:next_start"]) assert.ok(ids.includes(id), id);
    assert.match(result.checks.find(c => c.id === "kill_switch").detail, /das Wort des Notschalters ist 0$/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
