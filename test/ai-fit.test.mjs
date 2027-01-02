import { test } from "node:test";
import assert from "node:assert/strict";
import { fitOf, memoryGb, modelFor, recommended } from "../src/ai-fit.mjs";
import { aiStatus } from "./support/ai-status.mjs";

const fits = status => Object.fromEntries(status.models.map(m => [m.id, fitOf(m, status)]));

test("a strong Mac gets the large models, a weak computer the small ones", () => {
  const strong = aiStatus({ ram: 32 });
  assert.equal(recommended("stems", strong), "stems-4");
  assert.equal(recommended("samples", strong), "sound-medium");
  const weak = aiStatus({ ram: 4, cores: 2, engine: "litert" });
  assert.equal(recommended("stems", weak), "stems-2");
  assert.equal(recommended("samples", weak), null, "no sound model runs in 4 GB");
  assert.deepEqual(fits(weak), { "stems-2": "ok", "stems-4": "ok", "stems-5": "memory", "sound-sfx": "memory", "sound-music": "memory", "sound-medium": "memory" });
});

test("without the Mac's graphics unit the small sound model is recommended, however much memory there is", () => {
  assert.equal(recommended("samples", aiStatus({ ram: 64, engine: "litert" })), "sound-sfx");
});

test("a computer no sound engine is made for still splits songs", () => {
  const intel = aiStatus({ ram: 16, engine: null });
  assert.equal(fits(intel)["sound-sfx"], "system");
  assert.equal(recommended("samples", intel), null);
  assert.equal(recommended("stems", intel), "stems-4");
});

test("a nearly full disk leaves the large model out and takes the next one", () => {
  const full = aiStatus({ ram: 32, free: 3 });
  assert.equal(fits(full)["sound-medium"], "space");
  assert.equal(recommended("samples", full), "sound-sfx");
  assert.equal(fits(aiStatus({ ram: 32, free: 0, installed: ["sound-medium"] }))["sound-medium"], "installed");
});

test("a phone gets the one sound model that is made for phones, with room for the files it makes", () => {
  const phone = aiStatus({ ram: 6, engine: "litert-app" });
  assert.deepEqual(fits(phone), { "stems-2": "ok", "stems-4": "ok", "stems-5": "memory", "sound-sfx": "ok" });
  assert.equal(recommended("samples", phone), "sound-sfx");
  assert.equal(fits(aiStatus({ ram: 6, free: 2, engine: "litert-app" }))["sound-sfx"], "space");
});

test("memory counts as it is sold", () => {
  const { memory } = aiStatus({ ram: 15.6 }).hardware;
  assert.equal(memoryGb(memory), 16);
  assert.equal(recommended("samples", aiStatus({ ram: 15.6 })), "sound-medium");
});

test("a tool takes the picked model, else one that is there, else the recommended one", () => {
  const both = aiStatus({ ram: 32, installed: ["stems-2", "stems-4"] });
  assert.equal(modelFor("stems", both, "stems-2"), "stems-2");
  assert.equal(modelFor("stems", both, "stems-5"), "stems-5", "a picked model that is not loaded yet stays picked");
  assert.equal(modelFor("stems", both, null), "stems-4");
  assert.equal(modelFor("stems", aiStatus({ ram: 32, installed: ["stems-2"] }), null), "stems-2");
  assert.equal(modelFor("stems", aiStatus({ ram: 32 }), null), "stems-4");
  assert.equal(modelFor("samples", aiStatus({ ram: 8, engine: "litert" }), "sound-medium"), "sound-sfx", "one that does not fit gives way");
});
