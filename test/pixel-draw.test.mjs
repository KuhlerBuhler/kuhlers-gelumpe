import { test } from "node:test";
import assert from "node:assert/strict";
import { linePixels, rectPixels, fillPixels } from "../src/pixel-draw.mjs";

const area = { width: 8, height: 6 };
const picture = set => Array.from({ length: area.height }, (_, y) => Array.from({ length: area.width }, (_, x) => (set.has(y * area.width + x) ? "#" : ".")).join(""));

test("a line has no gaps, in every direction the same pixels", () => {
  const down = linePixels([0, 0], [7, 3], 1, area);
  assert.equal(down.size, 8);
  const steep = linePixels([1, 5], [3, 0], 1, area);
  assert.equal(steep.size, 6, "one pixel per row");
});

test("a thick line stays inside the picture at the edge", () => {
  assert.deepEqual(picture(linePixels([0, 0], [7, 0], 2, area)), ["########", "########", "........", "........", "........", "........"]);
  assert.deepEqual(picture(linePixels([7, 5], [7, 5], 4, area)), ["........", "........", "........", "........", "......##", "......##"]);
});

test("a rectangle is an outline, drawn from any corner", () => {
  const box = ["........", ".#####..", ".#...#..", ".#...#..", ".#####..", "........"];
  assert.deepEqual(picture(rectPixels([1, 1], [5, 4], 1, area)), box);
  assert.deepEqual(picture(rectPixels([5, 4], [1, 1], 1, area)), box);
});

test("filling stops at a closed outline and does not slip through a diagonal", () => {
  const pixels = new Uint8Array(area.width * area.height);
  for (const i of rectPixels([1, 1], [5, 4], 1, area)) pixels[i] = 1;
  assert.deepEqual(picture(fillPixels(pixels, [3, 2], area)), ["........", "........", "..###...", "..###...", "........", "........"]);
  pixels.fill(0);
  for (const i of linePixels([0, 0], [5, 5], 1, area)) pixels[i] = 1;
  assert.equal(fillPixels(pixels, [0, 5], area).size, 15, "only the side below the diagonal");
  assert.equal(fillPixels(pixels, [-1, 2], area).size, 0);
});
