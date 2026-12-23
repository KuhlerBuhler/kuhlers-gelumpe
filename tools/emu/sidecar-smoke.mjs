#!/usr/bin/env node
/**
 * Start the frozen emulators (npm run build:sidecar) as the app does and ask each for a quick check.
 *
 *   node tools/emu/sidecar-smoke.mjs [binary] [esx-binary]
 *
 * The Electribe 2's: two all-zero files, no Korg bytes: check.py and its case modules load first, then zeros are no
 * firmware (400). A module the freeze left out is a 500 (server.py). GELUMPE_EMBEDDED makes the service test itself at the start:
 * Unicorn has to run, and the emulator's inner loop has to come from the C library in the bundle (arm_core.c), else it is several
 * times slower.
 *
 * The ESX-1's: a firmware made here, no Korg bytes: the three heads firmware.py reads ("KORG", model 0x71, the type,
 * version 1.02, the 32-bit words of each file add up to 0) and two instructions of our own at the reset vector. The
 * service takes it (200, "loaded", the versions of the heads), and a start is refused because the profile does not know
 * it (400): firmware.py, machine.py and the profile are in. The firmware's own places are hashes of Korg's code
 * (firmware.py SITES), so no made-up firmware gets further. The service runs with a CC that names no program and loads
 * the core built ahead at its start (server.py core_warning): a warning about the core means the bundle lacks it
 * (tools/esx/emu/native.py) or it does not load there.
 *
 * A server.py instead of a binary runs unfrozen with the venv's Python (python-env.mjs), to try this without a build;
 * it has no C library and no core built ahead and builds its own as usual, so those checks are the frozen binary's.
 */
import { spawn } from "node:child_process";
import { mkdtempSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { pythonEnv } from "./python-env.mjs";

const VSB_SIZE = 0x200100;
const PORT = 8791;
const TOKEN = "sidecar-smoke";
const ESX_PORT = 8792;
const ESX_TOKEN = "sidecar-smoke-esx";
// The ESX-1's three files in one upload, in this order and of these sizes (tools/esx/emu/server.py FIRMWARE_PARTS).
const ESX_PARTS = [["BFS", 0x80000], ["BSS", 0x200000], ["BDS", 0xF0000]];
// How the ESX-1's service begins a warning about its core at start (server.py core_warning): neither a core nor a
// compiler, or a core built ahead that does not load. ASCII only: the frozen service on Windows writes to the pipe in
// cp1252, read here as UTF-8, so an umlaut would never match.
const CORE_WARNING = "Achtung: Der SH-3-Kern ";
const dir = fileURLToPath(new URL("../../src-tauri/binaries/", import.meta.url));
const built = prefix => join(dir, readdirSync(dir).find(f => f.startsWith(prefix)) ?? "");
const binary = process.argv[2] || built("Gelumpe Emulator-");
const esxBinary = process.argv[3] || built("Gelumpe ESX Emulator-");
const temp = mkdtempSync(join(tmpdir(), "gelumpe-sidecar-"));
const running = [];

/** Starts `file` (a server.py: with the venv's Python) with `args` and the variables `env`, as the app does. */
function start(file, args, env) {
  const unfrozen = file.endsWith(".py");
  const it = { log: "", exited: null, unfrozen };
  it.service = spawn(unfrozen ? pythonEnv().python : file, unfrozen ? [file, ...args] : args, { env: { ...process.env, ...env } });
  it.service.stdout.on("data", d => { it.log += d; });
  it.service.stderr.on("data", d => { it.log += d; });
  it.service.on("exit", code => { it.exited = code; });
  it.service.on("error", error => { it.exited = error.message; });
  running.push(it);
  return it;
}

/** Null once the service on `port` answers at all (401 included), else why it does not. */
async function answers(it, port) {
  for (let i = 0; i < 60 && it.exited === null; i++) {
    if (await fetch(`http://127.0.0.1:${port}/`).then(() => true, () => false)) return null;
    await new Promise(r => setTimeout(r, 1000));
  }
  return `The service does not answer (${it.exited === null ? "no answer after 60 s" : `ended: ${it.exited}`}).`;
}

async function e2() {
  const it = start(binary, ["--port", String(PORT), "--sd-dir", join(temp, "sd"), "--ephemeral", "--parent-pid", String(process.pid)],
    { E2_EMU_TOKEN: TOKEN, GELUMPE_EMBEDDED: "1" });
  const down = await answers(it, PORT);
  if (down) return [it, false, down];
  const r = await fetch(`http://127.0.0.1:${PORT}/check?quick=1`, {
    method: "POST", headers: { "X-Emu-Token": TOKEN }, body: new Uint8Array(2 * VSB_SIZE),
  });
  const text = await r.text();
  if (r.status !== 400) return [it, false, `POST /check?quick=1 with zeros: ${r.status} ${text}\nExpected 400 (no firmware) after the imports.`];
  const { selftest, helpers } = await (await fetch(`http://127.0.0.1:${PORT}/status`, { headers: { "X-Emu-Token": TOKEN } })).json();
  const ok = selftest?.ok === true && (it.unfrozen || helpers?.arm_core === "prebuilt");
  return [it, ok, `POST /check?quick=1 with zeros: 400. The check and its case modules load.\n` +
    `Self-test ${JSON.stringify(selftest)}, C helpers ${JSON.stringify(helpers)}${ok ? "" : "\nExpected ok and arm_core prebuilt."}`];
}

/** The ESX-1's three files made here: each a head as Korg's ("KORG", model 0x71, the type, version 1.02 as digits), then
 * zeros, the .BFS with `bra` to itself and `nop` at the reset vector (0xA0000000, its first content byte), and the word
 * at 28 that makes the 32-bit words of the file add up to 0. Nothing of Korg's files. */
function esxFirmware() {
  const body = new Uint8Array(ESX_PARTS.reduce((n, [, size]) => n + size, 0));
  let at = 0;
  for (const [kind, size] of ESX_PARTS) {
    const file = body.subarray(at, at + size);
    const view = new DataView(file.buffer, file.byteOffset, file.byteLength);
    file.set(new TextEncoder().encode(`KORG\0\0\0\x71${kind} 01020000`));
    if (kind === "BFS") view.setUint32(32, 0xAFFE0009);
    let sum = 0;
    for (let i = 0; i < size; i += 4) sum = (sum + view.getUint32(i)) >>> 0;
    view.setUint32(28, (0x100000000 - sum) >>> 0);
    at += size;
  }
  return body;
}

async function esx() {
  // Frozen, no compiler: only the core in the bundle keeps the service from saying it cannot build one.
  const env = { ESX_EMU_TOKEN: ESX_TOKEN, ...(esxBinary.endsWith(".py") ? {} : { CC: join(temp, "no-compiler") }) };
  const it = start(esxBinary, ["--port", String(ESX_PORT), "--sm-dir", join(temp, "sm"), "--ephemeral", "--parent-pid", String(process.pid)], env);
  const down = await answers(it, ESX_PORT);
  if (down) return [it, false, down];
  const post = async (route, body) => {
    const r = await fetch(`http://127.0.0.1:${ESX_PORT}${route}`, { method: "POST", headers: { "X-Emu-Token": ESX_TOKEN }, body });
    const text = await r.text();
    let json = null;
    try { json = JSON.parse(text); } catch { /* the text says it */ }
    return { status: r.status, text, json };
  };
  const loaded = await post("/firmware", esxFirmware());
  const versions = loaded.json?.firmware?.versions;
  const took = loaded.status === 200 && loaded.json?.state === "loaded" && loaded.json.firmware.build === null
    && Boolean(loaded.json.firmware.reason) && ["bootloader", "os", "dsp"].every(k => versions?.[k] === "1.02");
  const lines = [`POST /firmware with a firmware made here: ${loaded.status} ${loaded.text}`];
  if (!took) return [it, false, [...lines, "Expected 200, state loaded, versions 1.02 and build null with a reason."].join("\n")];
  const started = await post("/start", new Uint8Array(0));
  lines.push(`POST /start: ${started.status} ${started.text}`);
  if (started.status !== 400 || !/kennt/.test(started.json?.error ?? "")) {
    return [it, false, [...lines, "Expected 400: the profile does not know the firmware (firmware.identify)."].join("\n")];
  }
  if (!it.unfrozen && it.log.includes(CORE_WARNING)) {
    return [it, false, [...lines, "The bundle's SH-3 core built ahead (native.prebuilt_name) is missing or does not load: without a compiler it cannot start."].join("\n")];
  }
  return [it, true, [...lines, `The ESX-1's service takes the firmware and the profile refuses it at the start${it.unfrozen ? "" : "; the core built ahead is in the bundle and loads"}.`].join("\n")];
}

let ok = true;
for (const smoke of [e2, esx]) {
  const [it, passed, message] = await smoke();
  console.log(it.log.trim());
  console[passed ? "log" : "error"](message);
  it.service.kill();
  ok &&= passed;
}
for (const it of running) it.service.kill();
process.exit(ok ? 0 : 1);
