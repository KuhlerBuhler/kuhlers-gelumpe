import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";

// find-pins.py against a software JTAG target (tools/jtag/rescue/test_find_pins.py)
test("find-pins.py finds the J9 wire order on a fake TAP", () => {
  const r = spawnSync("python3", ["-I", "tools/jtag/rescue/test_find_pins.py"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stdout + r.stderr);
});
