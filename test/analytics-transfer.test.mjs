import assert from "node:assert/strict";
import { test } from "node:test";
import { beginTransfer } from "../site/app/analytics-transfer.mjs";

const id = "7ea77972-e9c2-4e8d-b73b-efc2b601dc3d";
function recorder(meta) {
  const events = [];
  const finish = beginTransfer(meta, { capture: (event, props) => events.push([event, props]), uuid: () => id });
  return { events, finish };
}

test("a transfer preserves the attempt and distinguishes initiated download from confirmed writes", () => {
  const { events, finish } = recorder({ feature: "plugins", route: "download", item_id: "public-preset" });
  finish("initiated");
  finish("success");
  assert.deepEqual(events, [
    ["transfer_started", { feature: "plugins", route: "download", item_id: "public-preset", attempt_id: id }],
    ["transfer_result", { feature: "plugins", route: "download", item_id: "public-preset", attempt_id: id, outcome: "initiated" }],
  ]);
});

test("fallback changes the actual route while cancellation and errors contain no private data", () => {
  const { events, finish } = recorder({ feature: "firmware", route: "file_picker", name: "secret.vsb", path: "/Users/private", bytes: [1], error: new Error("secret") });
  finish("error", { route: "download", error_code: "failed", message: "secret", where: "/Users/private" });
  assert.deepEqual(events[1], ["transfer_result", { feature: "firmware", route: "download", attempt_id: id, outcome: "error", error_code: "failed" }]);
  assert.doesNotMatch(JSON.stringify(events), /secret|Users|bytes|message|where/);
  const cancelled = recorder({ feature: "firmware", route: "file_picker" });
  cancelled.finish("cancelled");
  assert.equal(cancelled.events[1][1].outcome, "cancelled");
});

test("analytics cannot prevent an operation when its sink fails", () => {
  const finish = beginTransfer({ feature: "effects", route: "usb" }, { uuid: () => id, capture: () => { throw new Error("offline"); } });
  assert.doesNotThrow(() => finish("success"));
});

test("missing domain metadata does not create generic unclassified download events", () => {
  const { events, finish } = recorder();
  finish("initiated");
  assert.deepEqual(events, []);
});

test("an effect transfer retains only its bounded kind and preset slot", () => {
  const { events, finish } = recorder({ feature: "effects", route: "usb", effect_kind: "mfx", slot: 12, preset_name: "private" });
  finish("success");
  assert.equal(events[1][1].effect_kind, "mfx");
  assert.equal(events[1][1].slot, 12);
  assert.equal(events[1][1].preset_name, undefined);
  const bad = recorder({ feature: "effects", route: "usb", effect_kind: "private", slot: -1 });
  assert.equal(bad.events[0][1].effect_kind, undefined);
  assert.equal(bad.events[0][1].slot, undefined);
});

test("an attempt not accepted for analysis never emits a later unpaired result", () => {
  const events = [];
  let allowed = false;
  const finish = beginTransfer({ feature: "plugins", route: "usb", item_id: "snake" }, {
    uuid: () => id,
    capture(event, props) { if (!allowed) return false; events.push([event, props]); return true; },
  });
  allowed = true;
  finish("success");
  assert.deepEqual(events, []);
});
