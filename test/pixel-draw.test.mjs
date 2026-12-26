import { test } from "node:test";
import assert from "node:assert/strict";
import { linePixels, rectPixels, fillPixels, scalePixels, cutPixels, flatten } from "../src/pixel-draw.mjs";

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

test("a piece is cut out, scaled and laid over the picture, also over its edge", () => {
  const base = new Uint8Array(area.width * area.height);
  for (const i of rectPixels([0, 0], [2, 2], 1, area)) base[i] = 1;
  const pixels = cutPixels(base, { x: 1, y: 0, width: 2, height: 2 }, area);
  assert.deepEqual([...pixels], [1, 1, 0, 1]);
  const big = scalePixels(pixels, { width: 2, height: 2 }, { width: 4, height: 4 });
  assert.deepEqual([...big], [1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1]);
  const ink = { drawn: new Int8Array(area.width * area.height).fill(-1) };
  ink.drawn.fill(1, 5 * area.width);
  const show = piece => { const p = flatten([ink, piece], area); return picture({ has: i => p[i] === 1 }); };
  const piece = { x: 6, y: 4, width: 4, height: 4, pixels: big, invert: false, see: false };
  assert.deepEqual(show(piece), ["........", "........", "........", "........", "......##", "########"]);
  assert.deepEqual(show({ ...piece, x: -2, y: 2 }), ["........", "........", "##......", "##......", "##......", "########"]);
  assert.deepEqual(show({ ...piece, x: 0, y: 2 }), ["........", "........", "####....", "####....", "..##....", "..######"], "light pixels cover");
  assert.deepEqual(show({ ...piece, x: 0, y: 2, see: true }).at(-1), "########", "or show what is below");
  assert.deepEqual(show({ ...piece, x: 0, y: 2, invert: true }), ["........", "........", "........", "........", "##......", "##..####"]);
  const light = flatten([{ drawn: new Int8Array(ink.drawn.length).fill(1) }, { ...piece, x: 0, y: 0, invert: true, text: "x" }], area);
  assert.equal(picture({ has: i => light[i] === 1 })[2], "##..####", "light letters on a dark picture, the ground stays");
});
