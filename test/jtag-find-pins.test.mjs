import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync } from "node:fs";
import { join } from "node:path";

// find-pins.py against a software JTAG target (tools/jtag/rescue/test_find_pins.py)
test("find-pins.py finds the J9 wire order on a fake TAP", () => {
  const r = spawnSync("python3", ["-I", "tools/jtag/rescue/test_find_pins.py"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("check-vsb.py and the RAM read-back gate in rescue.sh", () => {
  const r = spawnSync("python3", ["-I", "tools/jtag/rescue/test_rescue.py"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("JTAG rescue shell scripts parse and pass shellcheck", () => {
  const dir = "tools/jtag/rescue";
  for (const f of readdirSync(dir).filter((n) => n.endsWith(".sh"))) {
    const r = spawnSync("bash", ["-n", join(dir, f)], { encoding: "utf8" });
    assert.equal(r.status, 0, f + r.stderr);
  }
  // the scripts debrick.sh runs; catch.sh is a kept record of a way that did not work
  const used = ["setup-pi.sh", "start.sh", "debrick.sh", "late.sh", "rescue.sh"].map((f) => join(dir, f));
  const sc = spawnSync("shellcheck", ["-S", "warning", ...used], { encoding: "utf8" });
  if (sc.error) return; // no shellcheck on this machine; CI runners have it
  assert.equal(sc.status, 0, sc.stdout);
});

test("Windows launcher start.ps1 parses", () => {
  const script =
    '$e=$null; [System.Management.Automation.Language.Parser]::ParseFile("tools/jtag/rescue/start.ps1",[ref]$null,[ref]$e) | Out-Null; ' +
    "if ($e.Count) { $e | ForEach-Object { $_.ToString() }; exit 1 }";
  const r = spawnSync("pwsh", ["-NoProfile", "-Command", script], { encoding: "utf8" });
  if (r.error) return; // no PowerShell here; GitHub's Linux runners ship pwsh
  assert.equal(r.status, 0, r.stdout + r.stderr);
});
