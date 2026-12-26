import { test } from "node:test";
import assert from "node:assert/strict";
import { nextTry, TRIES, shapeOf, effectPicture } from "../site/app/start-try.mjs";
import { FX_CATALOG } from "../data/fx/catalog.mjs";

test("plugins and effects take turns, every entry of both catalogs can come up", () => {
  assert.match(nextTry("plugin:snake", () => 0), /^fx:/);
  assert.match(nextTry("fx:ifx-lag", () => 0), /^plugin:/);
  assert.match(nextTry(null, () => 0), /^plugin:/);
  assert.match(nextTry(null, () => 0.99), /^fx:/);
  for (const [kind, before] of [["plugin", "fx:x"], ["fx", "plugin:x"]]) {
    const ids = TRIES[kind];
    assert.deepEqual(ids.map((_, i) => nextTry(before, () => (i + 0.5) / ids.length)), ids.map(id => `${kind}:${id}`));
  }
});

test("every catalog effect has a picture: its name on top, a shape for its block below", () => {
  for (const effect of FX_CATALOG) {
    assert.ok(effect.stages.some(s => shapeOf(s.unitName)), `${effect.id}: no shape for ${effect.stages.map(s => s.unitName).join(", ")} (SHAPES in site/app/start-try.mjs)`);
    const picture = effectPicture(effect);
    assert.equal(picture.length, 1024);
    assert.ok(picture.subarray(0, 256).some(b => b), `${effect.id}: the name`);
    const set = picture.subarray(256).reduce((sum, b) => sum + b.toString(2).replaceAll("0", "").length, 0);
    assert.ok(set > 100 && set < 128 * 48 / 2, `${effect.id}: ${set} pixels`);
  }
});
