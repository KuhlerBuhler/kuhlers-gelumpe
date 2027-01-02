import { test } from "node:test";
import assert from "node:assert/strict";
import { pixelText } from "../src/pixel-text.mjs";

const rows = ({ bits, width, height }) => Array.from({ length: height }, (_, y) => [...bits.slice(y * width, (y + 1) * width)].map(b => (b ? "#" : ".")).join(""));

test("text becomes pixels, six columns per letter without the last gap", () => {
  assert.deepEqual(rows(pixelText("Ö-")), [
    "#...#......",
    ".###.......",
    "#...#......",
    "#...#.#####",
    "#...#......",
    "#...#......",
    ".###.......",
  ]);
});

test("a letter with an accent the font lacks loses the accent, umlauts stay, other scripts are refused", () => {
  assert.deepEqual(pixelText("é„"), pixelText('e"'));
  assert.notDeepEqual(pixelText("ä"), pixelText("a"));
  assert.notDeepEqual(pixelText("Ü"), pixelText("U"));
  assert.equal(pixelText("Привет"), null);
  assert.equal(pixelText("\u007f"), null);
  assert.equal(pixelText(""), null);
});
