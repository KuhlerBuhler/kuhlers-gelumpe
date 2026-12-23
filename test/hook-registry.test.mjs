import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyPatches, PATCH_FORMAT } from "../src/patch.mjs";
import { sha256 } from "../src/firmware.mjs";
import { checkHooks, HOOK_KINDS, HOOK_POSITIONS } from "../src/hooks.mjs";
import { CHAINS, INCOMPATIBLE } from "../data/hooks.mjs";
import { CHAINS as ESX_CHAINS, INCOMPATIBLE as ESX_INCOMPATIBLE, KILL_SWITCH } from "../data/hooks-esx.mjs";
import { CONTENT as ESX_CODE } from "../data/patch-ram-esx.mjs";
import { makeEsxPart, makeFirmware } from "./helpers.mjs";

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const SPLASH = read("../data/patches/splash-editor.json");
const MFX = read("../data/patches/mfx-switch.json");
const [RUNTIME] = read("./fixtures/hooks-planned.json").patches;
const PATTERN_SWITCH = read("../data/patches/pattern-switch.json");
const FREE = 0x1a2100;

const hook = (site, chain, position = "before", swallow = false, kind = "instruction") => ({ site, kind, chain, position, swallow });
const patch = (id, ...hooks) => ({ id, hooks });

test("the built patches declare hooks that the chain table knows and that sit on bytes the patch writes", () => {
  for (const p of [SPLASH, MFX, PATTERN_SWITCH, RUNTIME]) assert.ok(checkHooks([p]).ok, `${p.id}: ${checkHooks([p]).reasons.join(" ")}`);
  for (const p of [SPLASH, MFX, PATTERN_SWITCH]) {
    assert.equal(p.version, 1, "the format stays version 1");
    assert.ok(p.hooks.length > 0);
    for (const h of p.hooks) {
      assert.ok(HOOK_KINDS.includes(h.kind) && HOOK_POSITIONS.includes(h.position) && typeof h.swallow === "boolean");
      const file = parseInt(h.site, 16) - 0xC0000000 + 0x100;
      const written = p.changes.some(c => c.bytes !== undefined && file >= c.file && file + 4 <= c.file + c.bytes.length / 2);
      assert.ok(written, `${p.id}: ${h.site} is not a word the patch writes`);
    }
  }
});

test("no site is listed twice within a chain of the table", () => {
  for (const [name, stages] of Object.entries(CHAINS)) {
    const sites = stages.flatMap(s => s.sites);
    assert.equal(new Set(sites).size, sites.length, `${name}: a site twice`);
  }
});

test("the splash editor and MFX 2 are accepted together, with no dependency, in either order", () => {
  for (const order of [[SPLASH, MFX], [MFX, SPLASH]]) {
    const res = checkHooks(order);
    assert.equal(res.ok, true, res.reasons.join(" "));
    assert.deepEqual(res.dependencies, []);
  }
});

test("input and frame runtime hooks coexist with splash and MFX while retaining the input dependency", () => {
  const core = { ...RUNTIME, hooks: RUNTIME.hooks.filter(h => ["0xC002837C", "0xC00836FC"].includes(h.site)) };
  assert.equal(core.hooks.length, 2);
  for (const order of [[SPLASH, MFX, core], [core, MFX, SPLASH]]) {
    const result = checkHooks(order);
    assert.equal(result.ok, true, result.reasons.join(" "));
    assert.equal(result.dependencies.length, 1);
    assert.match(result.dependencies[0], /mfx-switch.*script-runtime.*0xC002837C/);
  }
  for (const site of ["0xC002ADAC", "0xC0064D3C"]) {
    const overlap = { ...core, hooks: [...core.hooks, RUNTIME.hooks.find(h => h.site === site)] };
    const result = checkHooks([SPLASH, overlap]);
    assert.equal(result.ok, false);
    assert.equal(result.reasons.length, 1);
    assert.match(result.reasons[0], /splash-editor und script-runtime passen nicht zusammen/);
  }
});

test("two patches on the same site are refused, whatever the kind and position", () => {
  const res = checkHooks([patch("a", hook("0xC00700D8", "key-dispatch")), patch("b", hook("0xC00700D8", "key-dispatch", "after", false, "call"))]);
  assert.equal(res.ok, false);
  assert.equal(res.reasons.length, 1);
  assert.match(res.reasons[0], /^b: Einhängestelle 0xC00700D8 ist schon von a besetzt/);
  const once = checkHooks([patch("a", hook("0xC00700D8", "key-dispatch"), hook("0xC00700D8", "key-dispatch"))]);
  assert.match(once.reasons[0], /doppelt/);
});

test("two hooks on one stage of a chain are refused when one replaces, and fine when none does", () => {
  const sites = ["0xC006EDE4", "0xC006EE00"];
  const replace = checkHooks([patch("a", hook(sites[0], "pattern-set", "replace", true)), patch("b", hook(sites[1], "pattern-set"))]);
  assert.equal(replace.ok, false);
  assert.match(replace.reasons[0], /Kette "pattern-set" an derselben Stelle \(select\), und a ersetzt dort/);
  assert.equal(checkHooks([patch("a", hook(sites[0], "pattern-set")), patch("b", hook(sites[1], "pattern-set"))]).ok, true);
});

test("an upstream hook that can swallow is a dependency for the hooks behind it, not a refusal", () => {
  const res = checkHooks([MFX, RUNTIME]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  const key = res.dependencies.filter(d => d.includes("0xC00700D8"));
  assert.equal(key.length, 1);
  assert.match(key[0], /^mfx-switch: Der Haken an 0xC00700D8 \(Kette "key-dispatch"\) liegt hinter dem Haken von script-runtime an 0xC002837C, der Ereignisse verschlucken kann/);
  assert.match(key[0], /Was script-runtime verschluckt, erreicht mfx-switch nicht/);
  assert.deepEqual(checkHooks([RUNTIME, MFX]).dependencies, res.dependencies, "the order of the list does not matter");
  const reverse = checkHooks([patch("late", hook("0xC002837C", "key-dispatch")), patch("early", hook("0xC00700D8", "key-dispatch", "before", true))]);
  assert.deepEqual(reverse.dependencies, [], "a swallowing hook downstream of a plain one is no dependency");
  const plain = checkHooks([patch("up", hook("0xC002837C", "key-dispatch")), patch("down", hook("0xC00700D8", "key-dispatch"))]);
  assert.deepEqual(plain.dependencies, [], "an upstream hook that cannot swallow is no dependency");
});

test("the pattern switch and patternChange at 0xC0081F50 are accepted: the wheel hook still calls set_number", () => {
  const res = checkHooks([PATTERN_SWITCH, RUNTIME]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual(checkHooks([RUNTIME, PATTERN_SWITCH]).dependencies, res.dependencies, "the order of the list does not matter");
  assert.ok(res.dependencies.length > 0 && res.dependencies.every(d => d.startsWith("pattern-switch:") && d.includes("script-runtime") && d.includes("0xC002837C")), res.dependencies.join("\n"));
  const wheel = hook("0xC006513C", "pattern-set", "replace");
  const clash = checkHooks([patch("a", wheel), patch("b", hook("0xC006EE00", "pattern-set"))]);
  assert.equal(clash.ok, false, "two hooks on the entries of the selection, one replacing, are still refused");
});

test("the old splash editor and the runtime are refused as a pair, once", () => {
  for (const order of [[SPLASH, RUNTIME], [RUNTIME, SPLASH]]) {
    const res = checkHooks(order);
    assert.equal(res.ok, false);
    assert.equal(res.reasons.length, 1, res.reasons.join(" "));
    assert.match(res.reasons[0], /^splash-editor und script-runtime passen nicht zusammen: .*0xC002ADAC.*0xC0064D3C/);
  }
  assert.deepEqual(INCOMPATIBLE.map(p => p.patches), [["splash-editor", "script-runtime"]]);
  const sites = SPLASH.hooks.map(h => h.site);
  for (const site of ["0xC002ADAC", "0xC0064D3C"]) {
    assert.ok(sites.includes(site) && RUNTIME.hooks.some(h => h.site === site), `${site} is owned by both`);
  }
});

test("the splash editor, MFX 2 and the pattern switch go together, and what it costs is reported", () => {
  const res = checkHooks([SPLASH, MFX, PATTERN_SWITCH]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(res.dependencies.length, 2, res.dependencies.join("\n"));
  assert.ok(res.dependencies.every(d => d.startsWith("pattern-switch:") && d.includes("von mfx-switch an 0xC00700D8")));
});

test("a hook the table does not know, or a malformed one, is refused with the reason", () => {
  const bad = (h, text) => assert.match(checkHooks([patch("x", h)]).reasons[0], text);
  bad(hook("0xC00700D8", "no-such-chain"), /Kette "no-such-chain" ist nicht bekannt/);
  bad(hook("0xC00700DC", "key-dispatch"), /gehört nicht zur Kette "key-dispatch"/);
  bad(hook("00700D8", "key-dispatch"), /Adresse im Abbild/);
  bad(hook("0x00700D8F", "key-dispatch"), /Adresse im Abbild/);
  bad({ ...hook("0xC00700D8", "key-dispatch"), kind: "jump" }, /kind ist einer von/);
  bad({ ...hook("0xC00700D8", "key-dispatch"), position: "middle" }, /position ist einer von/);
  bad({ ...hook("0xC00700D8", "key-dispatch"), swallow: "yes" }, /swallow ist true oder false/);
  bad({ ...hook("0xC00700D8", "key-dispatch"), chain: [] }, /chain nennt eine Kette/);
  bad(null, /keine Beschreibung/);
  assert.match(checkHooks([{ id: "x", hooks: {} }]).reasons[0], /hooks ist eine Liste/);
  assert.deepEqual(checkHooks([{ id: "data" }, null]).reasons, [], "a patch without hooks is not registered");
});

test("applyPatches refuses colliding hooks before it touches the image, and passes dependencies on", async () => {
  const vsb = await makeFirmware();
  const change = async (id, hooks) => ({
    format: PATCH_FORMAT, version: 1, id, hooks,
    changes: [{ file: FREE + (id === "a" ? 0 : 16), bytes: "e12fff1e", expect: await sha256(vsb.subarray(FREE, FREE + 4)) }],
  });
  const a = await change("a", [hook("0xC00700D8", "key-dispatch", "before", true)]);
  const clash = await applyPatches(vsb, [a, await change("b", [hook("0xC00700D8", "key-dispatch")])]);
  assert.equal(clash.ok, false);
  assert.match(clash.reasons[0], /schon von a besetzt/);
  const behind = await applyPatches(vsb, [await change("a", [hook("0xC002837C", "key-dispatch", "before", true)]), await change("b", [hook("0xC00700D8", "key-dispatch")])]);
  assert.equal(behind.ok, true, behind.reasons.join(" "));
  assert.equal(behind.dependencies.length, 1);
  const alone = await applyPatches(vsb, [a]);
  assert.deepEqual(alone.dependencies, []);
});

const vsbPath = process.env.E2_VSB;
test("the built splash editor and MFX 2 patch the own firmware together", { skip: vsbPath ? false : "E2_VSB not set" }, async () => {
  const vsb = new Uint8Array(readFileSync(vsbPath));
  const res = await applyPatches(vsb, [SPLASH, MFX]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual(res.dependencies, []);
});

test("the recording worker uses the native CommandTask site on both hardware builds", () => {
  for (const site of [0xC002A628, 0xC0027898]) {
    const p = { ...patch("recorder", hook(`0x${site.toString(16)}`, "command-task", "after", false, "call")), builds: [site === 0xC0027898 ? "synth" : "stock"] };
    assert.equal(checkHooks([p]).ok, true);
  }
});

// ---- the ESX-1's OS: the device follows from builds, its chains are data/hooks-esx.mjs -----------------------------------
const KEY_INIT = "0x0C0CB69C";
const esxHook = (site = KEY_INIT, chain = "start") => ({ site, kind: "literal", chain, position: "after", swallow: false });
// every patch of the ESX-1 that hooks asks the kill switch's word first (data/hooks-esx.mjs, KILL_SWITCH)
const KILL_SHARE = { at: "0x0C1AA43C", length: 4, with: "kill-switch", what: "the kill word", source: "tools/esx/patch/kill_switch.py:KILL_WORD" };
const esx = (id, ...hooks) => ({ id, builds: ["esx"], hooks, shares: [KILL_SHARE] });

test("the ESX-1's table: one start stage at the key init's pool word, in the OS's code, with evidence, no pairs", () => {
  assert.deepEqual(Object.keys(ESX_CHAINS), ["start"]);
  assert.deepEqual(ESX_CHAINS.start.map(s => [s.id, s.sites]), [["key-init", [0x0C0CB69C]]]);
  for (const [name, stages] of Object.entries(ESX_CHAINS)) {
    const sites = stages.flatMap(s => s.sites);
    assert.equal(new Set(sites).size, sites.length, `${name}: a site twice`);
    for (const stage of stages) {
      assert.match(stage.evidence ?? "", /\S/, `${name}/${stage.id} has no evidence`);
      for (const site of stage.sites) assert.ok(site >= ESX_CODE.start && site < ESX_CODE.end && site % 4 === 0, `${name}: 0x${site.toString(16)}`);
    }
  }
  assert.deepEqual(ESX_INCOMPATIBLE, []);
});

test("a patch of the ESX-1 hooks into the start at the key init, alone; a second one on that site is refused", () => {
  const one = checkHooks([esx("a", esxHook())]);
  assert.equal(one.ok, true, one.reasons.join(" "));
  assert.deepEqual(one.hooks.map(h => [h.patch, h.site, h.chains[0].stageId]), [["a", 0x0C0CB69C, "key-init"]]);
  const two = checkHooks([esx("a", esxHook()), esx("b", esxHook())]);
  assert.equal(two.ok, false);
  assert.deepEqual(two.reasons, ["b: Einhängestelle 0x0C0CB69C ist schon von a besetzt."]);
});

test("a site of the ESX-1 outside its OS's code, an Electribe 2 site, or an unknown chain is refused, naming the ESX-1's table", () => {
  const bad = (patch, text) => assert.match(checkHooks([patch]).reasons.join(" "), text);
  bad(esx("x", esxHook("0x0C1AA400")), /^x: Haken 1: site ist eine Adresse im Code des OS der ESX-1 wie "0x0C0CB69C"/);
  bad(esx("x", esxHook("0xC00700D8", "key-dispatch")), /site ist eine Adresse im Code des OS der ESX-1/);
  bad(esx("x", esxHook(KEY_INIT, "key-dispatch")), /die Kette "key-dispatch" ist nicht bekannt \(data\/hooks-esx\.mjs\)/);
  bad(esx("x", esxHook("0x0C0CB6A0")), /die Stelle gehört nicht zur Kette "start" \(data\/hooks-esx\.mjs\)/);
  bad(patch("x", esxHook()), /^x: Haken 1: site ist eine Adresse im Abbild wie "0xC00700D8"/);
  bad({ id: "x", builds: ["stock"], hooks: [esxHook()] }, /site ist eine Adresse im Abbild/);
});

test("a patch of the ESX-1 that hooks has to share the kill switch's word; the kill switch itself and the Electribe 2's do not", () => {
  assert.equal(KILL_SWITCH.word, Number(KILL_SHARE.at));
  const without = checkHooks([{ id: "x", builds: ["esx"], hooks: [esxHook()] }]);
  assert.deepEqual(without.reasons, ["x: hakt in das OS der ESX-1 ein, ohne das Wort des Notschalters zu teilen (shares mit kill-switch an 0x0C1AA43C, Länge 4; tools/esx/patch/kill_switch.py, kill_share)"]);
  for (const share of [{ ...KILL_SHARE, at: "0x0C1AA440" }, { ...KILL_SHARE, with: "other" }, { ...KILL_SHARE, length: 8 }]) {
    assert.equal(checkHooks([{ id: "x", builds: ["esx"], hooks: [esxHook()], shares: [share] }]).ok, false, JSON.stringify(share));
  }
  assert.equal(checkHooks([{ id: "kill-switch", builds: ["esx"], hooks: [esxHook()] }]).ok, true, "the provider asks nobody");
  assert.equal(checkHooks([{ id: "x", builds: ["esx"], hooks: [], changes: [] }]).ok, true, "a patch that does not hook asks nothing");
  assert.equal(checkHooks([patch("b", hook("0xC00700D8", "key-dispatch"))]).ok, true, "the Electribe 2's firmware keeps EXIT itself");
});

test("builds that name the ESX-1 and an Electribe 2 build are refused: a site means one device or the other", () => {
  for (const builds of [["esx", "stock"], ["hacktribe", "esx"], ["esx", "synth"]]) {
    const res = checkHooks([{ id: "both", builds, hooks: [esxHook()] }]);
    assert.deepEqual(res.reasons, ["both: builds nennt die ESX-1 und die Electribe 2 zugleich, ein Patch ist für ein Gerät gemacht"], builds.join());
  }
  assert.equal(checkHooks([esx("a", esxHook()), patch("b", hook("0xC00700D8", "key-dispatch"))]).ok, true,
    "a patch of each device in one list: each against its own table");
});

test("hooks of the two devices never meet, though both tables have a chain called start", () => {
  const e2Replace = checkHooks([esx("a", { ...esxHook(), position: "replace" }), patch("b", hook("0xC00289D8", "start", "replace"))]);
  assert.deepEqual([e2Replace.ok, e2Replace.reasons], [true, []], "the first stage of each start chain, both replacing");
  const swallow = checkHooks([esx("s", { ...esxHook(), swallow: true }), patch("c", hook("0xC002ADAC", "start", "before", true))]);
  assert.deepEqual([swallow.ok, swallow.dependencies], [true, []], "an ESX-1 hook that can swallow is upstream of no Electribe 2 hook");
  assert.deepEqual(swallow.hooks.map(h => [h.patch, h.device]), [["s", "esx"], ["c", "e2"]]);
});

test("applyPatches refuses colliding hooks of the ESX-1 before it touches the .BSS", async () => {
  const bss = makeEsxPart("BSS", { size: 0x200000 });
  const file = 0x0C0CB69C - 0x0C080000 + 0x20;
  const change = async (id, at) => ({
    format: PATCH_FORMAT, version: 1, id, builds: ["esx"], hooks: [esxHook()], shares: [KILL_SHARE],
    changes: [{ file: at, bytes: "0c1d0000", expect: await sha256(bss.subarray(at, at + 4)) }],
  });
  const alone = await applyPatches(bss, [await change("a", file)]);
  assert.equal(alone.ok, true, alone.reasons.join(" "));
  const clash = await applyPatches(bss, [await change("a", file), await change("b", 0x150000)]);
  assert.equal(clash.ok, false);
  assert.equal(clash.bytes, undefined);
  assert.match(clash.reasons[0], /schon von a besetzt/);
});
