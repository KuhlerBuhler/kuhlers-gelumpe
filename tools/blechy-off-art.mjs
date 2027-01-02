/**
 * Blechy's power-off animation for the app's preview: the pictures the patch draws (tools/patch/power_off.py sequence()),
 * one per 10 ms of its second, as a BLLA file in data/blechy-off.mjs. Run it again after a change to the sequence;
 * test/loading-anim.test.mjs compares the two.
 *
 *     node tools/blechy-off-art.mjs
 */
import { spawnSync } from "node:child_process";
import { existsSync, writeFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { encodeAnimation, FRAME_BYTES } from "../src/loading-anim.mjs";

const OUT = new URL("../data/blechy-off.mjs", import.meta.url);
const root = fileURLToPath(new URL("..", import.meta.url));
const venv = fileURLToPath(new URL(process.platform === "win32" ? "emu/.venv/Scripts/python.exe" : "emu/.venv/bin/python", import.meta.url));
const SLOTS = 100;   // one picture per percent of the power-off time

/** The pictures of the patch, one Uint8Array per slot. */
export function patchFrames() {
  const python = process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
  const code = `import sys; sys.path.insert(0, "tools/patch"); import power_off; print("".join(power_off.sequence(10 * s).hex() for s in range(${SLOTS})))`;
  const run = spawnSync(python, ["-c", code], { cwd: root, encoding: "utf8" });
  if (run.status !== 0) throw new Error(run.stderr || String(run.error));
  const all = Uint8Array.from(Buffer.from(run.stdout.trim(), "hex"));
  return Array.from({ length: SLOTS }, (_, s) => all.slice(s * FRAME_BYTES, (s + 1) * FRAME_BYTES));
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { bytes } = encodeAnimation({ progress: patchFrames() });
  writeFileSync(OUT, `// Written by tools/blechy-off-art.mjs: Blechy's power-off animation as the patch draws it, a BLLA file in base64.\nexport const BLECHY_OFF = "${Buffer.from(bytes).toString("base64")}";\n`);
  console.log(`data/blechy-off.mjs, ${bytes.length} bytes`);
}
