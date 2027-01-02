import { test } from "node:test";
import assert from "node:assert/strict";
import { takenElsewhere } from "../src/fx-collection.mjs";

test("takenElsewhere: every id on the other places, not the place's own", () => {
  const taken = takenElsewhere({ 1: "catalog:A", 2: "own1", 3: "catalog:A", 4: "" }, 2);
  assert.deepEqual([...taken].sort(), ["catalog:A"]);
  assert.deepEqual([...takenElsewhere({ 1: "catalog:A" }, 1)], []);
  assert.deepEqual([...takenElsewhere({}, 1)], []);
});
