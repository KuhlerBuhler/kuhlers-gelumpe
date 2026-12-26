/** The Python side of the Stem Extractor (tools/ai/): its own unittest, and the lock file the app loads by. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL("../tools/ai/", import.meta.url));
const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");

test("the checkpoint reader, the ONNX writer and the frames hold", { timeout: 120000 }, t => {
  const probe = spawnSync(python, ["-c", "import numpy"], { encoding: "utf8" });
  if (probe.status && !process.env.CI) return t.skip("numpy not installed: pip install -r tools/ai/requirements.txt");
  assert.equal(probe.status, 0, probe.stderr);
  const run = spawnSync(python, ["-B", "-m", "unittest", "test_worker"], { cwd: folder, encoding: "utf8", timeout: 100000 });
  assert.equal(run.status, 0, run.stderr || run.error?.message);
});

test("every file the app may load has an https address, a size and a SHA-256", () => {
  const files = [];
  const walk = node => {
    if (!node || typeof node !== "object") return;
    if (node.url) files.push(node);
    else Object.values(node).forEach(walk);
  };
  walk(JSON.parse(readFileSync(new URL("../data/ai-models.json", import.meta.url), "utf8")));
  assert.ok(files.length > 20);
  for (const file of files) {
    assert.match(file.url, /^https:\/\/(github\.com|raw\.githubusercontent\.com|huggingface\.co|files\.pythonhosted\.org|repo1\.maven\.org|dl\.google\.com)\//);
    assert.match(file.sha256, /^[0-9a-f]{64}$/, file.url);
    assert.ok(Number.isInteger(file.size) && file.size > 0, file.url);
  }
});
