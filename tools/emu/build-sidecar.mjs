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
 * (tools/esx/emu/native.py), and so is the inner loop of the Electribe 2's emulator
 * (arm_core.c): CC, else cc or gcc. No firmware goes in: the binaries are only the code.
 */
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { basename } from "node:path";
import { fileURLToPath } from "node:url";
import { pythonEnv, targetTriple } from "./python-env.mjs";
import { clearCfgInFile } from "./pe-flags.mjs";
import { ROOT, data, desktopNative, modules, withoutOpenssl } from "./bundle-files.mjs";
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
// The C helpers, built here because the user's computer has no compiler; the source's SHA-256 inside tells native_build.py that
// the library belongs to the source beside it.
const cc = process.env.CC || ["cc", "gcc"].find(name => !spawnSync(name, ["--version"]).error);
if (!cc) {
  console.error("Kein C-Compiler gefunden (cc oder gcc). Mit CC einen angeben.");
  process.exit(1);
}
const ccFlags = win ? ["-static-libgcc"]
  : process.platform === "darwin" ? (triple.startsWith("x86_64") ? ["-arch", "x86_64", "-mmacosx-version-min=10.13"] : ["-arch", "arm64", "-mmacosx-version-min=11.0"]) : [];
const helpers = desktopNative.map(source => {
  const name = basename(source, ".c"), stampFile = `${work}/${name}-hash.c`, library = `${work}/libgelumpe_${name}.so`;
  const digest = createHash("sha256").update(readFileSync(ROOT + source)).digest("hex");
  // Marked for export on Windows: once arm_core.c marks its own functions, GCC exports nothing that is not marked.
  writeFileSync(stampFile, `${win ? "__declspec(dllexport) " : ""}const char gelumpe_source_sha256[] = "${digest}";\n`);
  run(cc, ["-O2", "-ffp-contract=off", "-shared", "-fPIC", ...ccFlags, "-o", library, ROOT + source, stampFile, "-lm"]);
  return { source, library };
});
// Unicorn loads only its shared library (unicorn.dll, libunicorn.so.2, libunicorn.2.dylib) from unicorn/lib; the wheel also
// carries the static library (unicorn.lib 48 MB on Windows, libunicorn.a 31 MB on Linux), which stays out.
// --collect-binaries misses libunicorn.so.2: its patterns know lib*.so, not a versioned name.
const [ucmd, uargs] = command(python, ["-c", "import importlib.util as u; print(u.find_spec('unicorn').submodule_search_locations[0])"]);
const unicornDir = spawnSync(ucmd, uargs, { encoding: "utf8" }).stdout?.trim();
const unicornLibs = unicornDir ? readdirSync(`${unicornDir}/lib`).filter(f => /\.(dll|dylib)$|\.so(\.\d+)*$/.test(f)) : [];
if (!unicornLibs.length) {
  console.error(`Unicorns Bibliothek nicht gefunden (${unicornDir || "unicorn fehlt"}).`);
  process.exit(1);
}
run(...command(python, [
  "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
  ...withoutOpenssl.flatMap(name => ["--exclude-module", name]),
  "--name", "gelumpe-emu",
  "--distpath", `${work}/dist`, "--workpath", `${work}/work`, "--specpath", work,
  // Every folder a case module puts on sys.path (test/sidecar-build.test.mjs holds that): doom_loader_cases imports tools/doom,
  // sysex_cases tools/device (hot_patch.py), sample_store_probe_cases tools/device.
  ...modules.flatMap(folder => ["--paths", ROOT + folder]),
  "--hidden-import", "machine", "--hidden-import", "check",
  // The check workers import their case modules by name at run time (parallel.py), where PyInstaller sees no import.
  ...readdirSync(path(".")).filter(f => /_cases\.py$/.test(f)).flatMap(f => ["--hidden-import", f.slice(0, -3)]),
  // Unicorn's modules (it imports its arch modules by name), its shared library and its version (bootcache.py).
  "--collect-submodules", "unicorn", "--copy-metadata", "unicorn",
  ...unicornLibs.flatMap(f => ["--add-binary", `${unicornDir}/lib/${f}${sep}unicorn/lib`]),
  // Our own data the cases and builders read at run time (bundle-files.json): no firmware. Among it lang-de's Korg texts
  // (check.py's dsp_stream knows its in-place effect names from them), the traced SysEx and flash paths DEV MODE keeps closed
  // (sysex_trace.closed_regions), the egg's sample, what the cases once asked Node for (node_json.py: the app's users have no
  // Node), the layout build_bootstrap reads next to itself (frozen, that is the bundle's root), Blechy's sprites and the
  // display font for the power-off and card-error pictures, and the runtime's assembler sources (script_hooks.build).
  ...data.flatMap(([source, target]) => ["--add-data", `${ROOT}${source}${sep}${target}`]),
  "--add-data", `${work}/source-hash.txt${sep}.`,
  ...helpers.flatMap(({ source, library }) => ["--add-data", `${ROOT}${source}${sep}.`, "--add-binary", `${library}${sep}.`]),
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
  ...withoutOpenssl.flatMap(name => ["--exclude-module", name]),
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
