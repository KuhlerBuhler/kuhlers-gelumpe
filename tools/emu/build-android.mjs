#!/usr/bin/env node
/**
 * Put the emulator into the Android project: Python, Unicorn and the C helpers for arm64 as libraries, the rest as one zip.
 *
 *   NDK_HOME=... node tools/emu/build-android.mjs
 *
 * Needs the Android NDK, git, cmake, tar, zip and python3 with pip, on Linux or macOS. Writes into src-tauri/gen/android/app/src/main
 * (both gitignored):
 *   jniLibs/arm64-v8a/lib*.so   libpython, what it needs, libunicorn, libgelumpe_<helper>.so (native_build.py, the ESX-1's native.py), libgelumpe_starter.so (cpp/starter.c)
 *   assets/emulator.zip         lib/ (standard library), site/ (Unicorn's Python part), app/ (bundle-files.json, laid out as here)
 * Downloads and the built Unicorn stay in build/android-emulator/cache. No firmware goes in.
 */
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { availableParallelism } from "node:os";
import { basename, dirname, join } from "node:path";
import { ROOT, androidModules, data, modules, native, unicorn as UNICORN, withoutOpenssl } from "./bundle-files.mjs";
import { ensureRuntimePatches } from "../patch/ensure-runtime.mjs";

const PYTHON = { version: "3.14.11", sha256: "7d4ee7897a964d7045a4f0938d19491583a5e747165d69ad25dfa038189e8ab4" };
const API = 24;             // minSdk of the app, and what python.org's package is built for
const PAGE = 16384;         // Android devices with 16 KB pages load nothing aligned to less

const fail = message => { console.error(message); process.exit(1); };
const run = (cmd, args, opts = {}) => {
  const r = spawnSync(cmd, args, { stdio: ["ignore", "inherit", "inherit"], ...opts });
  if (r.error || r.status !== 0) fail(`Fehlgeschlagen: ${cmd} ${args.join(" ")}${r.error ? ` (${r.error.message})` : ""}`);
  return r.stdout;
};
const read = (cmd, args) => run(cmd, args, { stdio: ["ignore", "pipe", "inherit"], encoding: "utf8" });
const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");

const ndk = process.env.NDK_HOME || process.env.ANDROID_NDK_HOME;
if (!ndk || !existsSync(ndk)) fail("Android-NDK fehlt: NDK_HOME setzen.");
const host = `${ndk}/toolchains/llvm/prebuilt`;
const bin = `${host}/${readdirSync(host)[0]}/bin`;

const work = `${ROOT}build/android-emulator`;
const cache = `${work}/cache`;
const stage = `${work}/stage`;
const main = `${ROOT}src-tauri/gen/android/app/src/main`;
const libs = `${main}/jniLibs/arm64-v8a`;
rmSync(stage, { recursive: true, force: true });
for (const dir of [cache, `${stage}/app`, `${stage}/lib`, libs, `${main}/assets`]) mkdirSync(dir, { recursive: true });

async function python() {
  const archive = `${cache}/python-${PYTHON.version}.tar.gz`;
  if (!existsSync(archive)) {
    const url = `https://www.python.org/ftp/python/${PYTHON.version}/python-${PYTHON.version}-aarch64-linux-android.tar.gz`;
    const response = await fetch(url);
    if (!response.ok) fail(`${url}: HTTP ${response.status}`);
    writeFileSync(`${archive}.part`, Buffer.from(await response.arrayBuffer()));
    renameSync(`${archive}.part`, archive);
  }
  const digest = sha256(readFileSync(archive));
  if (digest !== PYTHON.sha256) fail(`Prüfsumme von ${archive} falsch: ${digest}`);
  const dir = `${work}/python`;
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir);
  run("tar", ["xzf", archive, "-C", dir]);
  return `${dir}/prefix`;
}

function unicorn() {
  const built = `${cache}/libunicorn-${UNICORN.commit}.so`;
  if (existsSync(built)) return built;
  const src = `${work}/unicorn`, out = `${work}/unicorn-build`;
  for (const dir of [src, out]) rmSync(dir, { recursive: true, force: true });
  run("git", ["-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1", "-b", UNICORN.version, "https://github.com/unicorn-engine/unicorn", src]);
  const commit = read("git", ["-C", src, "rev-parse", "HEAD"]).trim();
  if (commit !== UNICORN.commit) fail(`Unicorn ${UNICORN.version} zeigt auf ${commit}, erwartet ${UNICORN.commit}`);
  run("cmake", ["-S", src, "-B", out, "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=ON", "-DUNICORN_ARCH=arm",
    "-DUNICORN_BUILD_TESTS=OFF", "-DUNICORN_INSTALL=OFF", `-DCMAKE_TOOLCHAIN_FILE=${ndk}/build/cmake/android.toolchain.cmake`,
    "-DANDROID_ABI=arm64-v8a", `-DANDROID_PLATFORM=android-${API}`, `-DCMAKE_SHARED_LINKER_FLAGS=-Wl,-z,max-page-size=${PAGE}`]);
  run("cmake", ["--build", out, "-j", String(availableParallelism())]);
  cpSync(`${out}/libunicorn.so`, `${built}.part`, { dereference: true });
  renameSync(`${built}.part`, built);
  return built;
}

/** A C helper with its source's SHA-256 inside, which native_build.py and the ESX-1's native.py compare before they use the library. */
function helper(source) {
  const name = basename(source, ".c");
  const stamp = `${work}/${name}-hash.c`;
  writeFileSync(stamp, `const char gelumpe_source_sha256[] = "${sha256(readFileSync(ROOT + source))}";\n`);
  run(`${bin}/aarch64-linux-android${API}-clang`, ["-O2", "-ffp-contract=off", "-shared", "-fPIC", `-Wl,-z,max-page-size=${PAGE}`,
    "-o", `${libs}/libgelumpe_${name}.so`, ROOT + source, stamp, "-lm"]);
}

const files = dir => readdirSync(dir, { recursive: true, withFileTypes: true }).filter(f => f.isFile()).map(f => join(f.parentPath, f.name));

ensureRuntimePatches({ log: message => console.log(message) });
const prefix = await python();
const major = PYTHON.version.split(".").slice(0, 2).join(".");
for (const lib of [`libpython${major}.so`, "libsqlite3_python.so"]) cpSync(`${prefix}/lib/${lib}`, `${libs}/${lib}`);
cpSync(unicorn(), `${libs}/libunicorn.so`);
native.forEach(helper);
run(`${bin}/aarch64-linux-android${API}-clang`, ["-O2", "-shared", "-fPIC", `-Wl,-z,max-page-size=${PAGE}`, "-I", `${prefix}/include/python${major}`,
  "-o", `${libs}/libgelumpe_starter.so`, `${main}/cpp/starter.c`, "-L", libs, `-lpython${major}`]);

const leftOut = new RegExp(`/python${major}/(test|idlelib|tkinter|turtledemo|ensurepip|config-[^/]+)(/|$)|/__pycache__(/|$)|/lib-dynload/(${withoutOpenssl.join("|")})\\.`);
cpSync(`${prefix}/lib/python${major}`, `${stage}/lib/python${major}`, { recursive: true, filter: f => !leftOut.test(f) });

// Unicorn's Python part from its wheel; the library in it is for this computer and stays out.
run("python3", ["-m", "pip", "install", "-q", "--no-deps", "--no-compile", "--target", `${stage}/site`, `unicorn==${UNICORN.version}`]);
for (const dir of ["lib", "include"]) rmSync(`${stage}/site/unicorn/${dir}`, { recursive: true, force: true });

const put = rel => {
  mkdirSync(dirname(`${stage}/app/${rel}`), { recursive: true });
  cpSync(ROOT + rel, `${stage}/app/${rel}`, { recursive: true });
};
for (const dir of [...modules, ...androidModules]) readdirSync(ROOT + dir).filter(f => f.endsWith(".py") && !f.startsWith("test_")).forEach(f => put(`${dir}/${f}`));
data.forEach(([source]) => put(source));
native.forEach(put);

const shared = [...files(libs).filter(f => /lib(python|sqlite3_|unicorn|gelumpe_)[^/]*\.so$/.test(f)), ...files(`${stage}/lib`).filter(f => f.endsWith(".so"))];
run(`${bin}/llvm-strip`, ["--strip-unneeded", ...shared]);
for (const lib of shared) {
  const loads = read(`${bin}/llvm-readelf`, ["-lW", lib]).split("\n").filter(l => /^\s+LOAD\s/.test(l)).map(l => Number(l.trim().split(/\s+/).at(-1)));
  if (!loads.length || loads.some(align => align < PAGE)) fail(`${lib}: nicht auf 16-KB-Seiten ausgerichtet (${loads.join(", ")})`);
}

const zip = `${main}/assets/emulator.zip`;
rmSync(zip, { force: true });
run("zip", ["-qrX9", zip, "."], { cwd: stage });
const mb = f => (statSync(f).size / 1e6).toFixed(1);
console.log(`Python ${PYTHON.version}, Unicorn ${UNICORN.version}, ${shared.length} Bibliotheken auf 16-KB-Seiten`);
for (const f of [...files(libs), zip]) console.log(`${mb(f).padStart(6)} MB  ${f.slice(ROOT.length)}`);
