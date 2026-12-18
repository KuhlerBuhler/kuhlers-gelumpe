#!/usr/bin/env node
/**
 * Freeze the emulator services into one binary each for the Tauri app.
 *
 *   npm run build:sidecar
 *
 * Needs the venv from `npm run setup:emu` with PyInstaller in it
 * (tools/emu/requirements-build.txt; installed here if missing). The results
 * are src-tauri/binaries/Gelumpe Emulator-<target triple> (the Electribe 2's,
 * tools/emu/server.py) and Gelumpe ESX Emulator-<target triple> (the ESX-1's,
 * tools/esx/emu/server.py), the names Tauri expects for an external binary.
 * The ESX-1's SH-3 core is built here with the target's C compiler
 * (tools/esx/emu/native.py). No firmware goes in: the binaries are only the code.
 */
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { pythonEnv, targetTriple } from "./python-env.mjs";
import { clearCfgInFile } from "./pe-flags.mjs";
import { ensureRuntimePatches } from "../patch/ensure-runtime.mjs";

const path = rel => fileURLToPath(new URL(rel, import.meta.url));
const win = process.platform === "win32";
const sep = win ? ";" : ":";   // PyInstaller --add-data separator
const { python, command } = pythonEnv();
const run = (cmd, args, opts = {}) => {
  const r = spawnSync(cmd, args, { stdio: "inherit", ...opts });
  if (r.error || r.status !== 0) {
    console.error(`Fehlgeschlagen: ${cmd} ${args.join(" ")}${r.error ? ` (${r.error.message})` : ""}`);
    process.exit(1);
  }
};

if (!existsSync(python)) run("node", [path("setup.mjs")]);
run(...command(python, ["-m", "pip", "install", "-q", "-r", path("requirements-build.txt")]));

const triple = targetTriple()
  || /^host: (.+)$/m.exec(spawnSync("rustc", ["-vV"], { encoding: "utf8" }).stdout || "")?.[1];
if (!triple) {
  console.error("Zieltriple unbekannt: rustc fehlt. TAURI_TARGET_TRIPLE setzen.");
  process.exit(1);
}

// data/patches is added to the bundle below, and the set lists the runtime patches: they are built, not committed.
ensureRuntimePatches({ log: message => console.log(message) });

const work = path("../../build/sidecar");
rmSync(work, { recursive: true, force: true });
mkdirSync(work, { recursive: true });

/** What `python -c code` prints in the folder `cwd`, trimmed; `what` names it when it fails or `valid` refuses it.
 * Python prints in UTF-8 here: on a pipe it would take the system's code page (cp1252 on Windows before Python 3.15), and
 * a path with an umlaut would come back broken. */
function ask(what, code, cwd, valid, ...argv) {
  const [cmd, args] = command(python, ["-c", code, ...argv]);
  const r = spawnSync(cmd, args, { cwd, encoding: "utf8", env: { ...process.env, PYTHONUTF8: "1" } });
  const said = (r.stdout || "").trim();
  if (r.error || r.status !== 0 || !valid(said)) {
    console.error(`${what} fehlgeschlagen: ${r.stderr || r.error?.message || r.stdout}`);
    process.exit(1);
  }
  return said;
}

const STAMP = "import bootcache; print(bootcache.source_hash('patch'))";
const sha256 = said => /^[0-9a-f]{64}$/.test(said);
// The frozen bundle holds no .py file to hash, so the boot and result caches get the source's hash from this stamp (bootcache.py).
writeFileSync(`${work}/source-hash.txt`, ask("Quellhash", STAMP, path("."), sha256));
run(...command(python, [
  "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
  "--name", "gelumpe-emu",
  "--distpath", `${work}/dist`, "--workpath", `${work}/work`, "--specpath", work,
  // Every folder a case module puts on sys.path (test/sidecar-build.test.mjs holds that): doom_loader_cases imports tools/doom,
  // sysex_cases tools/device (hot_patch.py), sample_store_probe_cases tools/device.
  "--paths", path("."), "--paths", path("../patch"), "--paths", path("../doom"), "--paths", path("../dsp"), "--paths", path("../device"),
  "--hidden-import", "machine", "--hidden-import", "check",
  // The check workers import their case modules by name at run time (parallel.py), where PyInstaller sees no import.
  ...readdirSync(path(".")).filter(f => /_cases\.py$/.test(f)).flatMap(f => ["--hidden-import", f.slice(0, -3)]),
  "--collect-all", "unicorn",
  // Our own data the cases and builders read at run time (patch files, Blechy's block, the start image): no firmware.
  "--add-data", `${path("../../data/patches")}${sep}data/patches`,
  "--add-data", `${path("../../data/synth-map")}${sep}data/synth-map`,
  // lang-de's Korg texts: check.py's dsp_stream knows its in-place effect names in the DSP stream from them.
  "--add-data", `${path("../../data/lang/de")}${sep}data/lang/de`,
  "--add-data", `${path("../../data/script/blechy-block.hex")}${sep}data/script`,
  // The traced SysEx and flash paths DEV MODE keeps closed (sysex_trace.closed_regions) and the egg's sample (egg_sample.read_wav).
  "--add-data", `${path("../../data/traces")}${sep}data/traces`,
  "--add-data", `${path("../../data/egg/blech.wav")}${sep}data/egg`,
  // What the cases once asked Node for (node_json.py): the app's users have no Node.
  "--add-data", `${path("../../data/emu/node-results.json")}${sep}data/emu`,
  "--add-data", `${path("../../assets/blechy/splash.bin")}${sep}assets/blechy`,
  "--add-data", `${path("../../assets/blechy/loading.blla")}${sep}assets/blechy`,
  "--add-data", `${work}/source-hash.txt${sep}.`,
  // build_bootstrap reads its layout next to itself; frozen, that is the bundle's root.
  "--add-data", `${path("../doom/layout.json")}${sep}.`,
  // Blechy's sprites and the display font: the power-off and card-error pictures are drawn from them when a check builds them.
  "--add-data", `${path("../../assets/blechy/sprites")}${sep}assets/blechy/sprites`,
  "--add-data", `${path("../../data/script/font.mjs")}${sep}data/script`,
  // The runtime's assembler sources: a case that builds its own runtime (script_hooks.build) reads them next to the modules.
  ...readdirSync(path("../patch")).filter(f => /\.s$/.test(f)).flatMap(f => ["--add-data", `${path(`../patch/${f}`)}${sep}tools/patch`]),
  path("server.py"),
]));

const out = path("../../src-tauri/binaries");
mkdirSync(out, { recursive: true });
// The file's name is what Activity Monitor and the Task Manager show (measured: macOS takes it from the file, not from argv).
const target = `${out}/Gelumpe Emulator-${triple}${win ? ".exe" : ""}`;
copyFileSync(`${work}/dist/gelumpe-emu${win ? ".exe" : ""}`, target);
if (win) clearCfgInFile(target);   // otherwise Windows 10 kills the emulator at the first firmware instruction (pe-flags.mjs)
console.log(`Sidecar: ${target}`);

// The ESX-1's service, a program of its own (GPL-2.0-only, tools/esx). Its folder comes first: it has a machine.py,
// firmware.py, cardstore.py, check.py and server.py of its own, and its server.py appends tools/emu for what the two
// share (http_service.py, lifetime.py, flashstore.py, cachefiles.py).
const esx = path("../esx/emu");
mkdirSync(`${work}/esx`, { recursive: true });
// Frozen, its bootcache.py takes the stamp of its own source, tools/esx/emu (.py and sh3.c) and tools/esx/patch, for the
// source it cannot read (source_hash); the service keeps no starts, only the results of its checks (check.py).
writeFileSync(`${work}/esx/source-hash.txt`, ask("Quellhash der ESX-1", STAMP, esx, sha256));
// The SH-3 core, built here for the target with its C compiler under the name native.py looks for next to sh3.c; frozen,
// that is the bundle's root, where the core and its source go. The app's users need no compiler.
const core = ask("SH-3-Kern", "import sys, native; print(native.prebuild('sh3.c', sys.argv[1]))", esx, existsSync, `${work}/esx`);
run(...command(python, [
  "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
  "--name", "gelumpe-esx-emu",
  "--distpath", `${work}/dist`, "--workpath", `${work}/work`, "--specpath", work,
  // Every folder a module of tools/esx/emu puts on sys.path, in that order (test/sidecar-build.test.mjs holds that).
  "--paths", path("../esx/emu"), "--paths", path("../esx/patch"), "--paths", path("."),
  // What the service loads from its own folder, by name: found on --paths, tools/esx/emu before tools/emu.
  "--hidden-import", "machine", "--hidden-import", "firmware", "--hidden-import", "cardstore", "--hidden-import", "ssfdc",
  "--hidden-import", "native", "--hidden-import", "sh3", "--hidden-import", "startmodes",
  // The export check (POST /check) loads check.py when it runs, and its workers import the start scenarios and the case
  // modules by name (parallel.py), where PyInstaller sees no import, as for the Electribe 2.
  "--hidden-import", "check", "--hidden-import", "bootmap",
  ...readdirSync(esx).filter(f => /_cases\.py$/.test(f)).flatMap(f => ["--hidden-import", f.slice(0, -3)]),
  "--add-binary", `${core}${sep}.`,
  "--add-data", `${path("../esx/emu/sh3.c")}${sep}.`,
  "--add-data", `${work}/esx/source-hash.txt${sep}.`,
  path("../esx/emu/server.py"),
]));
// No CFG to clear: the ESX-1's core is ahead-of-time C, no code made at run time as with Unicorn.
const esxTarget = `${out}/Gelumpe ESX Emulator-${triple}${win ? ".exe" : ""}`;
copyFileSync(`${work}/dist/gelumpe-esx-emu${win ? ".exe" : ""}`, esxTarget);
console.log(`Sidecar: ${esxTarget}`);
