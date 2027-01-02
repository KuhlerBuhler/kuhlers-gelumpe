import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import PROTECTED from "../data/protected.mjs";
import { protectTable, DEV_OPEN } from "../src/sysex-table.mjs";
import { refusal, devClosedRegions } from "../src/protect.mjs";
import { allowedRegions } from "../src/plan.mjs";
import { BLECH } from "../src/protocol.mjs";
import { sysexVectors } from "./support/sysex-vectors.mjs";

// DEV MODE (docs/messungen/2026-11-14-dev-mode-sperrbereiche.md): with it on, BLECH WRITE may write the firmware image in RAM,
// except the regions that carry a write or a flash write. The firmware's half is tools/patch/blech_sysex.py, its emulator
// cases the DEV MODE group of tools/emu/sysex_cases.py.
const root = fileURLToPath(new URL("../", import.meta.url));
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const venv = join(root, "tools/emu/.venv/bin/python");
const python = process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
const IMAGE = [0xc0000000, 0xc0200000];
const DEV_FLAG = 0xc01910fc;

describe("the table with DEV MODE", () => {
  test("bit 9 is set on the firmware image and nowhere else, on hacktribe and stock", () => {
    for (const build of ["hacktribe", "stock"]) {
      const t = protectTable({ build });
      assert.deepEqual(t.regions.filter(r => r.flags & DEV_OPEN).map(r => r.id), ["firmware-image"], build);
      assert.ok(t.bytes.length <= 0x800, `${build}: ${t.bytes.length} bytes fit the room of the table`);
    }
  });

  test("the synth's table has no bit 9 and nothing closed on top: its RAM, and the windows of its effect records and the stub buffer", () => {
    const t = protectTable({ build: "synth" });
    assert.equal(t.regions.filter(r => r.flags & DEV_OPEN).length, 0);
    assert.deepEqual(t.regions.map(r => r.id), ["synth-ram", "synth-ram-high", "synth-ram-high-2"]);
    assert.equal(t.windows.length, 4);
  });

  for (const build of ["hacktribe", "stock"]) {
    test(`${build}: the closed regions lie in the image, in order, apart, with flags 0, and cover no write the editor declares`, () => {
      const closed = PROTECTED.devClosed[build];
      assert.ok(closed.length > 10);
      const t = protectTable({ build });
      for (const [i, r] of closed.entries()) {
        assert.ok(r.start >= IMAGE[0] && r.end <= IMAGE[1] && r.start < r.end, `${r.start.toString(16)}`);
        if (i) assert.ok(closed[i - 1].end <= r.start, `overlap at ${r.start.toString(16)}`);
        assert.ok(t.regions.some(x => x.start === r.start && x.end === r.end && x.flags === 0));
      }
      for (const d of allowedRegions({ build })) {
        const hit = closed.find(r => d.start < r.end && d.end > r.start);
        assert.equal(hit, undefined, `${d.what} lies in a closed region`);
      }
      assert.ok(closed.some(r => r.start <= DEV_FLAG && r.end >= DEV_FLAG + 4), "DEV_FLAG itself is closed");
    });
  }

  test("data/dev-closed.mjs is what the constants of blech_sysex.py and the trace files give", () => {
    const run = spawnSync(python, ["tools/emu/sysex_trace.py", "closed", "--check"], { cwd: root, encoding: "utf8" });
    assert.equal(run.status, 0, run.stderr);
  });

  test("the builder's constants are the editor's", () => {
    const run = spawnSync("python3", ["-c", "import sys, json; sys.path.insert(0, 'tools/patch'); import blech_sysex as b; print(json.dumps([b.FLAG_DEV, b.FLAG_DEV_ON, b.DEV_OPEN, b.DEV_FLAG]))"], { cwd: root, encoding: "utf8" });
    assert.equal(run.status, 0, run.stderr);
    assert.deepEqual(JSON.parse(run.stdout), [BLECH.FLAG_DEV, BLECH.FLAG_DEV_ON, DEV_OPEN, DEV_FLAG]);
  });

  test("no patch of the sets writes DEV_FLAG, so a built image starts with DEV MODE off", () => {
    for (const file of ["blech-sysex.json", "blech-sysex-stock.json", "blech-sysex-synth.json"]) {
      for (const c of read(`data/patches/${file}`).changes) {
        const at = 0xc0000000 + c.file - 0x100;   // a change names its offset in the VSB, behind the 0x100-byte head
        const end = at + (c.bytes?.length ?? 0) / 2;
        assert.ok(end <= DEV_FLAG || at >= DEV_FLAG + 4, `${file}: a change at ${at.toString(16)} covers DEV_FLAG`);
      }
    }
  });
});

describe("src/protect.mjs with DEV MODE", () => {
  const write = (addr, length = 16) => ({ space: "ram", op: "write", addr, length });

  test("off, a write into the image is refused as before; on, it passes", () => {
    assert.equal(refusal(write(0xc0100000)).region.id, "firmware-image");
    assert.equal(refusal(write(0xc0100000), { devMode: true }), null);
    assert.equal(refusal(write(0xc0100000), { devMode: true, build: "stock" }), null);
  });

  test("on, every closed region refuses at its first byte, its last word and across its lower edge", () => {
    for (const build of ["hacktribe", "stock"]) {
      for (const r of devClosedRegions(build)) {
        for (const [addr, length] of [[r.start, 1], [r.end - 4, 4], [r.start - 4, 8]]) {
          const got = refusal(write(addr, length), { devMode: true, build });
          assert.ok(got && got.region.id.startsWith("dev-closed-"), `${build} ${addr.toString(16)}`);
        }
      }
    }
  });

  test("on, the image's mirror, the regions outside the image and the synth stay refused", () => {
    assert.equal(refusal(write(0xc4100000), { devMode: true }).region.id, "firmware-image");
    assert.equal(refusal(write(0xc0210000), { devMode: true }).region.id, "task-stacks");
    assert.equal(refusal(write(0xc01ffff0), { devMode: true, build: "hacktribe" })?.region.id ?? null, null);
    assert.equal(refusal(write(0xc0100000), { devMode: true, build: "synth" }).region.id, "synth-ram");
  });

  test("a read is not changed by DEV MODE", () => {
    const read = { space: "ram", op: "read", addr: 0xc0172100, length: 64 };
    assert.equal(refusal(read, { devMode: true }), refusal(read));
  });

  test("the dev vectors are marked and differ from the plain ones only inside the image", () => {
    const plain = new Map(sysexVectors("hacktribe").map(v => [`${v.op}:${v.addr}:${v.length}`, v.status]));
    const dev = sysexVectors("hacktribe", { devMode: true });
    assert.ok(dev.every(v => v.dev === true));
    for (const v of dev) {
      const before = plain.get(`${v.op}:${v.addr}:${v.length}`);
      if (before === undefined || before === v.status) continue;
      assert.ok(v.op === "write" && v.addr >= IMAGE[0] && v.addr + v.length <= IMAGE[1], `${v.addr.toString(16)}`);
    }
    assert.ok(dev.some(v => v.op === "write" && v.status === BLECH.STATUS.OK && v.addr >= IMAGE[0] && v.addr + v.length <= IMAGE[1]), "some image writes pass");
  });
});
