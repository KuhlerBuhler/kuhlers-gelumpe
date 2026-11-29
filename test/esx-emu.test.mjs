import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { emuPython } from "./support/emu.mjs";
import { run, slots } from "./support/spawn.mjs";

// The ESX-1 tools (tools/esx/): the SH-3 core and the assembler, without firmware. One Python process
// per module, side by side. The core is C and is built on first use; without a C compiler its tests
// are skipped on a local machine, never in CI (CI=true), where a missing compiler is a failure.
const python = emuPython();
const probe = spawnSync(python, ["--version"], { encoding: "utf8" });
const noPython = probe.error ? `${python} not available` : false;
const emu = fileURLToPath(new URL("../tools/esx/emu/", import.meta.url));
const patch = fileURLToPath(new URL("../tools/esx/patch/", import.meta.url));
const compiler = noPython ? "" : spawnSync(python, ["-c", "import native; print(native.compiler() or '')"],
  { cwd: emu, encoding: "utf8" }).stdout?.trim();
const noCompiler = !compiler && process.env.CI !== "true" ? "no C compiler for the SH-3 core (tools/esx/emu/native.py)" : false;
const modules = dir => readdirSync(dir).filter(f => /^test_\w+\.py$/.test(f)).map(f => f.slice(0, -3)).sort();

async function unittest(dir, module) {
  const r = await run(python, ["-m", "unittest", module], { timeout: 600_000, cwd: dir });
  assert.ifError(r.error);
  const why = r.signal ? `was killed by ${r.signal}` : `exited ${r.status}`;
  assert.equal(r.status, 0, `${module} ${why}\n${r.stderr || r.stdout}`);
}

describe("ESX-1 emulator and assembler", { concurrency: slots, skip: noPython }, () => {
  for (const module of modules(emu)) test(`tools/esx/emu: ${module}`, { skip: noCompiler }, () => unittest(emu, module));
  for (const module of modules(patch)) test(`tools/esx/patch: ${module}`, () => unittest(patch, module));
});
