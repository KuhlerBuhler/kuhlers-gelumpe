import { after, before, describe, test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { applyPatches } from "../src/patch.mjs";
import { buildOf } from "../src/firmware.mjs";
import { BLECH_SET_URL, BLECH_SYNTH_SET_URL, loadBlechSet, samplerHead } from "../src/patcher.mjs";
import { run } from "./support/spawn.mjs";

// The boot menu's whole way between two builds, which check.py cannot run since it knows one original only: the red's menu
// starts the app's blue copy, the blue's menu the app's red copy, each followed to the main screen of the started firmware.
// E2_BLUE_VSB Korg's blue 2.02, with E2_VSB (Hacktribe's original) or E2_STOCK_VSB (Korg's red 2.02) or both.
const root = fileURLToPath(new URL("../", import.meta.url));
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1";
const venv = fileURLToPath(new URL(process.platform === "win32" ? "../tools/emu/.venv/Scripts/python.exe" : "../tools/emu/.venv/bin/python", import.meta.url));
const python = process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
const unicorn = spawnSync(python, ["-c", "import unicorn"], { encoding: "utf8" });
const blueFile = process.env.E2_BLUE_VSB;
const skipFor = file => (!local ? "emulation only runs in test:local or test:emu" : !file || !blueFile ? "firmware not set" : unicorn.status !== 0 ? "Unicorn not installed" : false);

const RED_FROM_BLUE = `import json, sys
from pathlib import Path
import boot_menu_cases
print(json.dumps(boot_menu_cases.case_red_from_blue(Path(sys.argv[1]).read_bytes()[0x100:])))`;

/** The copy as the Patcher page makes it. */
async function appCopy(file) {
  let input = new Uint8Array(readFileSync(file));
  const build = buildOf(input);
  if (build === "hacktribe") input = samplerHead(input);
  const set = await loadBlechSet(async url => JSON.parse(readFileSync(join(root, url), "utf8")), build === "synth" ? BLECH_SYNTH_SET_URL : BLECH_SET_URL);
  const res = await applyPatches(input, set.patches);
  assert.equal(res.ok, true, res.reasons?.join(" "));
  return res.bytes;
}

function suite(name, file) {
  describe(`the boot menu between the blue and ${name}`, { skip: skipFor(file) }, () => {
    let dir, red, blue;
    before(async () => {
      dir = mkdtempSync(join(tmpdir(), "gelumpe-boot-chain-"));
      red = join(dir, "red.VSB");
      blue = join(dir, "blue.VSB");
      writeFileSync(red, await appCopy(file));
      writeFileSync(blue, await appCopy(blueFile));
    });
    after(() => rmSync(dir, { recursive: true, force: true }));

    /** Runs one chain and holds its single result: an empty list is a chain that did not run. */
    async function passes(id, args, env = {}) {
      const path = ["tools/emu", "tools/patch", "tools/dsp"].map(d => join(root, d)).join(delimiter);
      const chain = await run(python, args, { cwd: root, env: { ...process.env, PYTHONPATH: path, ...env }, timeout: 3_600_000 });
      assert.ifError(chain.error);
      assert.notEqual(chain.stdout, "", chain.stderr.slice(-3000));
      const entries = JSON.parse(chain.stdout);
      assert.deepEqual(entries.map(e => e.id), [id]);
      assert.equal(entries[0].ok, true, entries[0].detail);
    }

    test("the red starts the blue with its sounds", () =>
      passes("bootmenu:blue_chain", [join(root, "tools/emu/boot_menu_cases.py"), "blue", "--patched", red, "--blue", blue]));
    test("the blue starts the red", () =>
      passes("bootmenu:red_blech_starts_from_blue", ["-c", RED_FROM_BLUE, blue], { E2_RED_BLECH_VSB: red }));
  });
}

suite("Hacktribe", process.env.E2_VSB);
suite("Korg's red 2.02", process.env.E2_STOCK_VSB);
