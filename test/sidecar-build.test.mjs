import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { posix } from "node:path";
import { spawnSync } from "node:child_process";
import { emuPython } from "./support/emu.mjs";
import { fileURLToPath } from "node:url";
import { androidModules, data, desktopNative, modules as folders, native, unicorn, withoutOpenssl } from "../tools/emu/bundle-files.mjs";

// The frozen emulator finds a module only in a folder build-sidecar.mjs gives PyInstaller with --paths. A folder a case
// module puts on sys.path and the build leaves out is a module missing at run time, and every export check fails.
// The ESX-1's service is a second binary with --paths of its own: its folder first, as its modules put it on sys.path
// before the folder they append, tools/emu, which has modules of the same names.
const root = fileURLToPath(new URL("../", import.meta.url));
const emu = "tools/emu";
const esx = "tools/esx/emu";
const read = rel => readFileSync(`${root}${rel}`, "utf8");
const folder = rel => posix.normalize(rel).replace(/\/$/, "");

/** The repository folder a sys.path expression of a module in `dir` names, e.g. ROOT / "tools" / "doom". ROOT is the
 * repository. */
function folderOf(expr, dir = emu) {
  const m = /^(ROOT|Path\(__file__\)(?:\.resolve\(\))?\.(?:parent|parents\[(\d)\]))((?:\s*\/\s*(?:"[^"]+"|'[^']+'))*)$/.exec(expr.trim());
  if (!m) return null;
  const up = m[2] === undefined ? 0 : Number(m[2]);
  const base = m[1] === "ROOT" ? "." : posix.normalize(`${dir}/${"../".repeat(up)}`);
  const parts = [...m[3].matchAll(/"([^"]+)"|'([^']+)'/g)].map(p => p[1] ?? p[2]);
  return folder(posix.join(base, ...parts));
}

/** The PyInstaller call in build-sidecar.mjs that freezes `name`: its --paths in their order and its hidden imports. */
function freezeOf(name) {
  const build = read(`${emu}/build-sidecar.mjs`);
  const start = build.indexOf(`"--name", "${name}"`);
  assert.ok(start >= 0, `build-sidecar.mjs freezes ${name}`);
  const call = build.slice(start, build.indexOf("]));", start));
  return {
    call,
    paths: [...call.matchAll(/"--paths", path\("([^"]+)"\)/g)].map(m => folder(posix.join(emu, m[1]))),
    hidden: [...call.matchAll(/"--hidden-import", "([^"]+)"/g)].map(m => m[1]),
  };
}

/** Each sys.path line of a module in `dir`: whether it puts its folders first (insert, [:0]) or last (append), and the
 * folders that have modules. */
function pathLines(dir, file) {
  const source = read(`${dir}/${file}`);
  const out = [];
  for (const line of source.split("\n").filter(l => /^\s*sys\.path(\.insert|\.append|\[:0\])/.test(l))) {
    for (const [, expr] of line.matchAll(/str\(((?:[^()]|\([^()]*\))*)\)/g)) {
      const found = folderOf(expr, dir);
      assert.ok(found, `${file}: sys.path entry ${expr} not understood, teach this test its folder`);
      const hasModules = existsSync(`${root}${found}`) && readdirSync(`${root}${found}`).some(f => f.endsWith(".py"));
      if (hasModules) out.push({ folder: found, last: /\.append\(/.test(line) });
    }
  }
  return out;
}

test("build-sidecar gives PyInstaller every folder the bundled modules put on sys.path", () => {
  const paths = new Set(folders);
  const modules = [...readdirSync(`${root}${emu}`).filter(f => /_cases\.py$/.test(f)), "check.py", "server.py"];
  const missing = [];
  for (const file of modules) {
    const source = read(`${emu}/${file}`);
    const roots = [...source.matchAll(/^ROOT = (.+)$/gm)].map(m => m[1]);
    for (const r of roots) assert.match(r, /Path\(__file__\)\.resolve\(\)\.parents\[2\]/, `${file}: ROOT is the repository`);
    for (const { folder: f } of pathLines(emu, file)) if (!paths.has(f)) missing.push(`${file}: ${f}`);
  }
  assert.deepEqual(missing, [], "add these folders to modules in tools/emu/bundle-files.json");
});

test("build-sidecar freezes the ESX-1's service with its own folder first and every folder its modules name", () => {
  const { paths } = freezeOf("gelumpe-esx-emu");
  assert.equal(paths[0], esx, "tools/esx/emu first: its machine.py, check.py and server.py, not the Electribe 2's");
  const modules = readdirSync(`${root}${esx}`).filter(f => /\.py$/.test(f) && !/^test_/.test(f));
  assert.ok(modules.includes("server.py"));
  const wrong = [];
  const first = new Set();
  const last = new Set();
  for (const file of modules) {
    const source = read(`${esx}/${file}`);
    for (const r of [...source.matchAll(/^ROOT = (.+)$/gm)].map(m => m[1])) {
      assert.match(r, /Path\(__file__\)\.resolve\(\)\.parents\[3\]/, `${file}: ROOT is the repository`);
    }
    for (const line of pathLines(esx, file)) {
      if (!paths.includes(line.folder)) wrong.push(`${file}: ${line.folder} is missing`);
      (line.last ? last : first).add(line.folder);
    }
  }
  assert.ok(last.has(emu), "the ESX-1's modules append tools/emu");
  // A folder put first is searched before one put last, in the frozen binary as in the source.
  for (const f of first) for (const l of last) if (paths.indexOf(f) > paths.indexOf(l)) wrong.push(`${f} must come before ${l}`);
  assert.deepEqual(wrong, [], "fix the --paths of gelumpe-esx-emu in tools/emu/build-sidecar.mjs");
  const missing = [...first, ...last].filter(f => ![...androidModules, ...folders].includes(f));
  assert.deepEqual(missing, [], "add these folders to androidModules in tools/emu/bundle-files.json");
});

test("the ESX-1's binary names every module its service loads from tools/esx/emu as a hidden import", () => {
  const { hidden } = freezeOf("gelumpe-esx-emu");
  const imported = [...read(`${esx}/server.py`).matchAll(/^(?:from (\w+) import|import (\w+))/gm)].map(m => m[1] ?? m[2]);
  const own = [...new Set(imported)].filter(name => existsSync(`${root}${esx}/${name}.py`)).sort();
  assert.ok(own.includes("machine") && own.includes("sh3"), own.join(" "));
  assert.deepEqual(own.filter(name => !hidden.includes(name)), [], "add them as --hidden-import of gelumpe-esx-emu");
});

test("the ESX-1's binary carries its export check: check.py, the modules its workers import by name, and the workers start", () => {
  const { call, hidden } = freezeOf("gelumpe-esx-emu");
  // The case modules come as the Electribe 2's do, every *_cases.py of the folder.
  const cases = /readdirSync\(esx\)\.filter\(f => \/_cases\\\.py\$\/\.test\(f\)\)/.test(call)
    ? readdirSync(`${root}${esx}`).filter(f => /_cases\.py$/.test(f)).map(f => f.slice(0, -3)) : [];
  const tasks = [...read(`${esx}/check.py`).matchAll(/\("(\w+)", "\w+_task"/g)].map(m => m[1]);
  assert.ok(tasks.includes("bootmap") && tasks.includes("dsp_cases"), tasks.join(" "));
  assert.deepEqual(["check", ...new Set(tasks)].filter(name => ![...hidden, ...cases].includes(name)), [],
    "add them as --hidden-import of gelumpe-esx-emu");
  // Frozen, a spawned worker starts this same binary: without freeze_support it runs the service's main instead.
  assert.match(read(`${esx}/server.py`), /if __name__ == "__main__":\r?\n\s+import multiprocessing\r?\n\s+multiprocessing\.freeze_support\(\)/);
});

test("the ESX-1's binary carries its core built ahead, the core's source and the stamp of its own source", () => {
  const { call } = freezeOf("gelumpe-esx-emu");
  const build = read(`${emu}/build-sidecar.mjs`);
  // Built by native.py for the target under the name it looks for, and put into the bundle's root, where it looks frozen.
  assert.match(build, /native\.prebuild\('sh3\.c', sys\.argv\[1\]\)/);
  assert.match(call, /"--add-binary", `\$\{core\}\$\{sep\}\.`/);
  assert.match(read(`${esx}/native.py`), /return Path\(getattr\(sys, '_MEIPASS', ''\) or source\.parent\) \/ prebuilt_name\(source\)/);
  // sh3.core_id hashes the source next to sh3.py; frozen, that is the bundle's root too.
  assert.match(call, /"--add-data", `\$\{path\("\.\.\/esx\/emu\/sh3\.c"\)\}\$\{sep\}\.`/);
  assert.match(read(`${esx}/sh3.py`), /^SOURCE = Path\(__file__\)\.with_name\('sh3\.c'\)/m);
  // Its own stamp, made in tools/esx/emu (bootcache.py there) and read where its bootcache.py reads it frozen.
  assert.match(build, /writeFileSync\(`\$\{work\}\/esx\/source-hash\.txt`, ask\("[^"]+", STAMP, esx, sha256\)\)/);
  assert.match(call, /"--add-data", `\$\{work\}\/esx\/source-hash\.txt\$\{sep\}\.`/);
  assert.match(read(`${esx}/bootcache.py`), /^STAMP = "source-hash\.txt"$/m);
  assert.doesNotMatch(call, /unicorn/, "the ESX-1 needs no Unicorn");
});

test("the smoke's ESX-1 firmware has the sizes the service takes, and the smoke knows the service's warning", () => {
  const smoke = read(`${emu}/sidecar-smoke.mjs`);
  const server = read(`${esx}/server.py`);
  const sizes = text => [...text.matchAll(/[[(]"(\w+)", (0x[0-9A-F]+)[)\]]/g)].map(m => [m[1], Number(m[2])]);
  const parts = sizes(/^FIRMWARE_PARTS = (.+)$/m.exec(server)[1]);
  assert.equal(parts.length, 3);
  assert.deepEqual(sizes(/^const ESX_PARTS = (.+);$/m.exec(smoke)[1]), parts, "tools/esx/emu/server.py FIRMWARE_PARTS");
  // The start of both warnings about the core, in ASCII: the frozen service on Windows writes cp1252 to the smoke's pipe.
  const marker = /^const CORE_WARNING = "([^"]+)";$/m.exec(smoke)[1];
  assert.match(marker, /^[\x20-\x7e]+$/, "ASCII only");
  assert.match(server, /^ {4}warning = core_warning\(\)\r?\n {4}if warning:\r?\n {8}print\(f"Achtung: \{warning\}"/m);
  const said = marker.slice("Achtung: ".length);
  assert.ok(marker.startsWith("Achtung: ") && server.includes(`MISSING_COMPILER = ("${said}`), "server.py MISSING_COMPILER");
  assert.ok(server.includes(`return f"${said}{ready.name} lässt sich nicht laden: {error}"`), "a core that does not load");
});

test("the folder test reads the forms the case modules use", () => {
  assert.equal(folderOf('ROOT / "tools" / "doom"'), "tools/doom");
  assert.equal(folderOf('ROOT / "tools/patch"'), "tools/patch");
  assert.equal(folderOf("ROOT"), ".");
  assert.equal(folderOf("Path(__file__).parent"), "tools/emu");
  assert.equal(folderOf('Path(__file__).resolve().parents[1] / "patch"'), "tools/patch");
  assert.equal(folderOf("Path(__file__).resolve().parents[2]"), ".");
  assert.equal(folderOf("Path(__file__).resolve().parents[1] / 'device'"), "tools/device");
  assert.equal(folderOf("ROOT / 'tools' / \"device\""), "tools/device");
  assert.equal(folderOf("ROOT / 'tools\""), null);
  assert.equal(folderOf("ROOT / missing"), null);
  // The ESX-1's modules, one folder deeper: their own folder, and tools/emu, which they append.
  assert.equal(folderOf("Path(__file__).resolve().parent", esx), "tools/esx/emu");
  assert.equal(folderOf('Path(__file__).resolve().parents[2] / "emu"', esx), "tools/emu");
  assert.equal(folderOf('Path(__file__).resolve().parents[1] / "patch"', esx), "tools/esx/patch");
  assert.equal(folderOf("ROOT", esx), ".");
});

test("build-sidecar bundles the answers the cases once got from Node, where node_json.py looks for them", () => {
  const helper = read(`${emu}/node_json.py`);
  assert.match(helper, /^DATA = Path\(getattr\(sys, "_MEIPASS", ""\) or REPO\)/m, "frozen, the file is read from the bundle");
  assert.match(helper, /^FILE = DATA \/ "data" \/ "emu" \/ "node-results\.json"$/m);
  assert.ok(data.some(([source, target]) => source === "data/emu/node-results.json" && target === "data/emu"));
});

test("build-sidecar bundles the assembler sources the runtime build reads next to its modules", () => {
  const sources = readdirSync(`${root}tools/patch`).filter(f => f.endsWith(".s"));
  assert.ok(sources.length);
  for (const f of sources) assert.ok(data.some(([source, target]) => source === `tools/patch/${f}` && target === "tools/patch"), f);
  for (const [file, read_] of [["script_vm.py", /Path\(__file__\)\.with_suffix\('\.s'\)\.read_text\(\)/], ["script_hooks.py", /Path\(__file__\)\.with_name\(name\)\.read_text\(\)/]]) {
    assert.match(read(`tools/patch/${file}`), read_, `${file} reads its .s next to itself; the bundle puts it in tools/patch`);
  }
  assert.ok(data.some(([source, target]) => source === "tools/patch/ifx_quiet_dsp-code.json" && target === "tools/patch"));
});

test("build-sidecar passes the shared list on, and every file in it exists", () => {
  const build = read(`${emu}/build-sidecar.mjs`);
  assert.match(build, /\.\.\.modules\.flatMap\(folder => \["--paths", ROOT \+ folder\]\)/);
  assert.match(build, /\.\.\.data\.flatMap\(\(\[source, target\]\) => \["--add-data", `\$\{ROOT\}\$\{source\}\$\{sep\}\$\{target\}`\]\)/);
  for (const rel of [...folders, ...native, ...desktopNative, ...data.map(([source]) => source)]) assert.ok(existsSync(root + rel), rel);
});

// Without arm_core.c in the bundle the app's emulator falls back to the Python loop, several times slower, and nothing says so.
test("build-sidecar compiles the emulator's inner loop and bundles it with its source", () => {
  assert.ok(desktopNative.includes(`${emu}/arm_core.c`));
  assert.ok(native.includes(`${emu}/arm_core.c`), "the Android app ships it too");
  const build = read(`${emu}/build-sidecar.mjs`);
  assert.match(build, /desktopNative\.map\(source =>/);
  assert.match(build, /"--add-data", `\$\{ROOT\}\$\{source\}\$\{sep\}\.`, "--add-binary", `\$\{library\}\$\{sep\}\.`/);
  assert.match(build, /win \? "__declspec\(dllexport\) " : ""\}const char gelumpe_source_sha256/, "on Windows the checksum is exported like the functions");
  assert.match(read(`${emu}/sidecar-smoke.mjs`), /helpers\?\.arm_core === "prebuilt"/);
});

// Frozen, a module's __file__ sits in PyInstaller's temporary folder (on Windows %LOCALAPPDATA%\Temp\_MEIxxxx\mod.py), so
// Path(__file__).resolve().parents[2] is %LOCALAPPDATA% and a data file read from there is missing (issue #782: the
// preset cases looked for AppData\Local\data\patches\fx-catalog.json). The bundle's data files sit under sys._MEIPASS.
const FOLDERS = ["tools/emu", "tools/patch", "tools/doom", "tools/dsp", "tools/device"];
// Reached through an import, never called by the service: remote_press.panel_names serves the device command line only.
const DEVICE_ONLY = new Set(['tools/device/remote_press.py: text = (Path(__file__).resolve().parents[2] / "data" / "panel.mjs").read_text()']);

/** Every module file the app's emulator service can load: check.py and server.py, the case modules check.py runs by name, and what they import. */
function serviceModules() {
  const find = name => FOLDERS.map(f => `${f}/${name}.py`).find(rel => existsSync(`${root}${rel}`));
  const check = read(`${emu}/check.py`);
  const todo = ["check", "server", ...[...check.matchAll(/"(\w+_cases)"/g)].map(m => m[1])].map(find).filter(Boolean);
  const seen = new Set();
  while (todo.length) {
    const rel = todo.pop();
    if (seen.has(rel)) continue;
    seen.add(rel);
    for (const m of read(rel).matchAll(/^\s*(?:from\s+(\w+)\S*\s+import|import\s+([\w, ]+?)(?:\s+as\s+\w+)?\s*(?:#.*)?$)/gm)) {
      for (const name of (m[1] ?? m[2]).split(",").map(n => n.trim().split(/\s+/)[0])) {
        const file = find(name);
        if (file && !seen.has(file)) todo.push(file);
      }
    }
  }
  return [...seen].sort();
}

/** Lines of a module that build a data/ or assets/ path from its own place instead of from sys._MEIPASS. */
function dataFromFile(source) {
  const names = [...source.matchAll(/^(\w+)\s*=\s*(.*Path\(__file__\).*)$/gm)].filter(m => !m[2].includes("_MEIPASS")).map(m => m[1]);
  const base = [String.raw`Path\(__file__\)(?:\.resolve\(\))?\.parents\[\d\]`, ...names.map(n => String.raw`\b${n}\b`)].join("|");
  const joined = new RegExp(String.raw`(?:${base})\s*\/\s*["'](?:data|assets)\b`);
  return source.split("\n").filter(l => joined.test(l) && !l.includes("_MEIPASS")).map(l => l.trim());
}

test("the modules of the app's emulator read data and assets from the bundle when frozen", () => {
  const modules = serviceModules();
  assert.ok(modules.includes(`${emu}/preset_cases.py`) && modules.includes("tools/patch/synthaddr.py"), "the module walk reaches the case modules and their imports");
  const wrong = modules.flatMap(rel => dataFromFile(read(rel)).map(l => `${rel}: ${l}`)).filter(l => !DEVICE_ONLY.has(l));
  assert.deepEqual(wrong, [], "use Path(getattr(sys, \"_MEIPASS\", \"\") or Path(__file__).resolve().parents[2]) as the root of these paths");
});

test("the frozen-path check catches a data path built from __file__", () => {
  assert.deepEqual(dataFromFile('CATALOG = Path(__file__).resolve().parents[2] / "data" / "patches" / "fx-catalog.json"'),
    ['CATALOG = Path(__file__).resolve().parents[2] / "data" / "patches" / "fx-catalog.json"']);
  assert.deepEqual(dataFromFile('ROOT = Path(__file__).resolve().parents[2]\nX = ROOT / "assets/blechy"'), ['X = ROOT / "assets/blechy"']);
  assert.deepEqual(dataFromFile('ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])\nX = ROOT / "data" / "a.json"'), []);
  assert.deepEqual(dataFromFile('ROOT = Path(__file__).resolve().parents[2]\nsys.path.insert(0, str(ROOT / "tools" / "patch"))'), []);
});

test("the cases read their data from a bundle laid out as PyInstaller's onefile build lays it out", () => {
  const result = spawnSync(emuPython(), ["-m", "unittest", "discover", "-s", "tools/emu", "-p", "test_frozen_bundle.py"], {
    cwd: root, encoding: "utf8", timeout: 120_000,
  });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
});

test("nothing that runs in the emulator's process is under GPL-3.0, and OpenSSL stays out of both builds", () => {
  const shipped = [...[...folders, ...androidModules].flatMap(folder => readdirSync(root + folder).filter(f => f.endsWith(".py") && !f.startsWith("test_")).map(f => `${folder}/${f}`)),
    ...native, "src-tauri/gen/android/app/src/main/cpp/starter.c", "src-tauri/gen/android/app/src/main/java/de/kbproductions/gelumpe/EmulatorService.kt"];
  assert.deepEqual(shipped.filter(rel => /SPDX-License-Identifier: GPL-3/.test(read(rel))), [], "parts of Unicorn are GPL-2.0-only");
  assert.deepEqual(withoutOpenssl, ["_ssl", "_hashlib"]);
  assert.equal(read(`${emu}/build-sidecar.mjs`).split('...withoutOpenssl.flatMap(name => ["--exclude-module", name])').length, 3, "both sidecars");
  assert.doesNotMatch(read(`${emu}/build-android.mjs`), /libcrypto|libssl/);
});

test("the modules the emulator loads from other folders say that they are GPL-2.0", () => {
  const patch = readdirSync(`${root}tools/patch`).filter(f => f.endsWith(".py") && !f.startsWith("test_")).map(f => `tools/patch/${f}`);
  const loaded = [...serviceModules().filter(rel => !rel.startsWith(`${emu}/`)), ...patch];
  assert.ok(loaded.includes("tools/patch/synthaddr.py"), "the module walk reaches tools/patch");
  // artifacts.py: NOTICE, "Other GPL files outside tools/emu".
  const wrong = loaded.filter(rel => rel !== "tools/doom/artifacts.py" && !/^# SPDX-License-Identifier: GPL-2\.0-(only|or-later)$/m.test(read(rel)));
  assert.deepEqual(wrong, []);
});

test("the licence page names the Unicorn the apps ship, and every beta and release brings its source", () => {
  const page = read("site/licences.txt");
  assert.ok(page.includes(`Unicorn Engine ${unicorn.version}, unmodified`) && page.includes(`unicorn-${unicorn.version}-source.tar.gz`));
  assert.match(read(`${emu}/requirements.txt`), new RegExp(`^unicorn==${unicorn.version.replaceAll(".", "\\.")}$`, "m"));
  assert.match(read(".github/workflows/beta.yml"), /unicorn-source\.mjs dist-beta\n[\s\S]*beta-release\.mjs publish dist-beta/);
  assert.match(read(".github/workflows/release.yml"), /unicorn-source\.mjs dist-release\n[\s\S]*release\.mjs dist-release/);
});
