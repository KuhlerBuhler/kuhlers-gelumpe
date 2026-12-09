import { test } from "node:test";
import assert from "node:assert/strict";
import { fallAt } from "../site/app/start-hero.mjs";

const start = { x: 600, y: 500 };
const end = { x: 640, y: 1100 };
const hold = 400;
const at = scroll => fallAt({ start, end, hold, scroll, size: 72 });

test("Blechy rides up with the page, standing, until he reaches the hold line", () => {
  for (const scroll of [0, 50, 100]) {
    const p = at(scroll);
    assert.equal(p.y, start.y - scroll);
    assert.equal(p.x, start.x);
    assert.equal(p.standing, true);
    assert.equal(p.turn, 0);
  }
});

test("past the hold line he falls, spinning, and never moves up on the screen", () => {
  let last = -Infinity;
  for (let scroll = 101; scroll < 500; scroll += 7) {
    const p = at(scroll);
    if (p.standing) break;
    assert.ok(p.y >= last, `y ${p.y} at ${scroll}`);
    assert.ok(p.turn > 0 && p.turn < 360);
    last = p.y;
  }
});

test("he lands on the card and stays there: his screen spot follows the card from then on", () => {
  const far = at(2000);
  assert.equal(far.standing, true);
  assert.equal(far.turn, 360);
  assert.equal(far.x, end.x);
  assert.equal(far.y, end.y - 2000);
  // where the fall ends, the falling path meets the card's spot
  let s = 100;
  while (!at(s + 1).standing) s++;
  assert.ok(Math.abs(at(s).y - (end.y - s)) < 3, "no jump at the landing");
});
