import { test } from "node:test";
import assert from "node:assert/strict";
import { restoreMasterEffects } from "../src/restore-master.mjs";
import { makeFirmwareWithArrays, makeRecord } from "./helpers.mjs";
import { menuLength, setMenuLength, recordOf, RECORD } from "../src/presets.mjs";

const record = (bytes, slot) => {
  const at = recordOf(bytes, "mfx", slot);
  return bytes.slice(at.file, at.file + RECORD);
};

test("restores a master slot from the supplied image and preserves its former record at the end", async () => {
  const source = await makeFirmwareWithArrays([{ kind: "mfx", slot: 10, record: makeRecord("mfx", { name: "Factory", devices: { mfx: 1 } }) }]);
  const target = await makeFirmwareWithArrays([{ kind: "mfx", slot: 10, record: makeRecord("mfx", { name: "Custom", devices: { mfx: 2 } }) }]);
  const effects = [{ slot: 10, factory: "Factory", displaced: "Custom" }];
  const result = restoreMasterEffects(target, source, effects);
  assert.equal(result.ok, true, result.reason);
  assert.deepEqual(record(result.bytes, 10), record(source, 10));
  assert.deepEqual(record(result.bytes, 34), record(target, 10));
  assert.equal(menuLength(result.bytes, "mfx").value, 34);
  assert.equal(menuLength(target, "mfx").value, 33);
  const again = restoreMasterEffects(result.bytes, source, effects);
  assert.deepEqual(again.bytes, result.bytes);
  const wrong = restoreMasterEffects(target, source, [{ slot: 10, factory: "Factory", displaced: "Wrong" }]);
  assert.equal(wrong.ok, false);
  assert.equal(menuLength(target, "mfx").value, 33);
});

test("a full menu or a later mismatch refuses the entire exchange without changing the input", async () => {
  const source = await makeFirmwareWithArrays([{ kind: "mfx", slot: 10, record: makeRecord("mfx", { name: "Factory" }) }]);
  const target = await makeFirmwareWithArrays([{ kind: "mfx", slot: 10, record: makeRecord("mfx", { name: "Custom" }) }]);
  const before = target.slice();
  const effects = [{ slot: 10, factory: "Factory", displaced: "Custom" }, { slot: 11, factory: "Missing", displaced: "Other" }];
  assert.equal(restoreMasterEffects(target, source, effects).ok, false);
  assert.deepEqual(target, before);
  setMenuLength(target, "mfx", 100);
  const full = target.slice();
  assert.equal(restoreMasterEffects(target, source, effects.slice(0, 1)).ok, false);
  assert.deepEqual(target, full);
});
