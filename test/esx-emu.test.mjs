import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { emuPython } from "./support/emu.mjs";
import { run, slots } from "./support/spawn.mjs";

// The ESX-1 tools (tools/esx/): the SH-3 core, the board models and the assembler. One Python process
// per module, side by side; the modules that boot the firmware (FIRMWARE) one per case. The core is C and
// is built on first use; without a C compiler its tests are skipped on a local machine, never in CI
// (CI=true) or with ESX_EMU_REQUIRED=1, where a missing compiler is a failure. The service's tests (NO_CORE)
// drive it with a stand-in machine and run everywhere Python does, as the Electribe 2's (emu-service.test.mjs); their
// cases wait in real time (a paced run, the NAND saved each second), so they run one process per class.
const python = emuPython();
const probe = spawnSync(python, ["--version"], { encoding: "utf8" });
const noPython = probe.error ? `${python} not available` : false;
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1" || process.env.ESX_EMU_REQUIRED === "1";
const required = process.env.ESX_EMU_REQUIRED === "1";
const emu = fileURLToPath(new URL("../tools/esx/emu/", import.meta.url));
const patch = fileURLToPath(new URL("../tools/esx/patch/", import.meta.url));
const compiler = noPython ? "" : spawnSync(python, ["-c", "import native; print(native.compiler() or '')"],
  { cwd: emu, encoding: "utf8" }).stdout?.trim();
const noCompiler = !compiler && process.env.CI !== "true" && !required ? "no C compiler for the SH-3 core (tools/esx/emu/native.py)" : false;
const modules = dir => readdirSync(dir).filter(f => /^test_\w+\.py$/.test(f)).map(f => f.slice(0, -3)).sort();
const FIRMWARE = ["test_esx_firmware", "test_snapshot", "test_check", "test_start_phase_end"];
const NO_CORE = ["test_server"];
// Their firmware cases need the user's own firmware (ESX_FW_DIR), and only the emulation runs ask for that.
const env = !local ? { ...process.env, ESX_FW_DIR: "" } : process.env;

/** The cases of a module as `Class.test_name`, in file order. */
function cases(dir, module) {
  const out = [];
  let cls;
  for (const [, name, method] of readFileSync(`${dir}${module}.py`, "utf8").matchAll(/^class (\w+)|^    def (test_\w+)\(/gm)) {
    if (name) cls = name;
    else out.push(`${cls}.${method}`);
  }
  return out;
}

async function unittest(dir, target) {
  const r = await run(python, ["-m", "unittest", target], { timeout: 600_000, cwd: dir, env });
  assert.ifError(r.error);
  const why = r.signal ? `was killed by ${r.signal}` : `exited ${r.status}`;
  assert.equal(r.status, 0, `${target} ${why}\n${r.stderr || r.stdout}`);
}

describe("ESX-1 emulator and assembler", { concurrency: slots, skip: noPython }, () => {
  for (const module of modules(emu)) {
    if (FIRMWARE.includes(module)) {
      for (const name of cases(emu, module)) test(`tools/esx/emu: ${module} ${name}`, { skip: noCompiler }, () => unittest(emu, `${module}.${name}`));
    } else if (NO_CORE.includes(module)) {
      const classes = new Set(cases(emu, module).map(name => name.split(".")[0]));
      for (const cls of classes) test(`tools/esx/emu: ${module} ${cls}`, () => unittest(emu, `${module}.${cls}`));
    } else {
      test(`tools/esx/emu: ${module}`, { skip: noCompiler }, () => unittest(emu, module));
    }
  }
  for (const module of modules(patch)) test(`tools/esx/patch: ${module}`, () => unittest(patch, module));
});
