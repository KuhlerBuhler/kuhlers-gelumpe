import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import test from "node:test";
import assert from "node:assert/strict";
import { emuPython } from "./support/emu.mjs";

test("the IFX quiet runtime and DSP payload agree without firmware data", () => {
  const root = fileURLToPath(new URL("../", import.meta.url));
  const result = spawnSync(emuPython(), ["-m", "unittest", "discover", "-s", "tools/patch", "-p", "test_ifx_quiet*.py"], {
    cwd: root, encoding: "utf8", timeout: 120000,
  });
  assert.ifError(result.error);
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
});
