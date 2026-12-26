import { test } from "node:test";
import assert from "node:assert/strict";
import { createSilenceCheck } from "../site/app/silence-check.mjs";

/** A session as far as the check looks at it, a clock moved by hand, and what the check asked and revived. */
function setUp({ answers = false, ...opts } = {}) {
  const at = { time: 0, answers, hidden: false };
  const s = {
    sender: { heardAt: 0, disconnected: false },
    searches: 0, reservations: 0, busy: false,
    get reserved() { return this.reservations > 0; },
    reserve() { this.reservations++; return () => { this.reservations--; }; },
    async alive() { this.searches++; if (at.answers) this.sender.heardAt = at.time; return at.answers; },
  };
  const revived = [];
  at.session = s;
  const check = createSilenceCheck({ session: () => at.session, revive: async one => { revived.push(one); }, hidden: () => at.hidden, now: () => at.time, ...opts });
  const pass = async ms => { for (let t = 0; t < ms; t += 2000) { at.time += 2000; await check(); } };
  return { at, s, revived, check, pass };
}

test("a listed port that stays silent is revived once three searches in a row got no answer", async () => {
  const { s, revived, pass } = setUp();
  await pass(8000);
  assert.equal(s.searches, 0, "nothing is asked during a short silence");
  await pass(4000);
  assert.equal(s.searches, 2);
  assert.equal(revived.length, 0);
  await pass(2000);
  assert.deepEqual(revived, [s]);
});

test("a device that answers the search, or that only sends its clock, is left alone", async () => {
  const quiet = setUp({ answers: true });
  await quiet.pass(60_000);
  assert.ok(quiet.s.searches <= 6, "one search per quiet stretch");
  assert.equal(quiet.revived.length, 0);
  const clock = setUp();
  for (let i = 0; i < 30; i++) { clock.s.sender.heardAt = clock.at.time; await clock.pass(2000); }
  assert.equal(clock.s.searches, 0);
});

test("an answer in between starts the count anew", async () => {
  const { at, s, revived, pass } = setUp();
  await pass(12_000);
  assert.equal(s.searches, 2);
  at.answers = true;
  await pass(2000);
  at.answers = false;
  await pass(12_000);
  assert.equal(revived.length, 0);
});

test("a transfer is never asked over or cut off, however long the line is silent", async () => {
  const { s, revived, pass } = setUp();
  const release = s.reserve();
  await pass(600_000);
  assert.equal(s.searches, 0);
  assert.equal(revived.length, 0);
  release();
  await pass(6000);
  assert.equal(revived.length, 1, "after the transfer the dead port is found");
});

test("a transfer that starts while the last search runs keeps its session", async () => {
  const { s, revived, pass } = setUp();
  await pass(12_000);
  const { alive } = s;
  s.alive = async function () { this.reserve(); return alive.call(this); };
  await pass(2000);
  assert.equal(s.searches, 3);
  assert.equal(revived.length, 0);
});

test("a hidden page asks nothing; a session that is gone after the search is not revived", async () => {
  const { at, s, revived, pass } = setUp();
  at.hidden = true;
  await pass(60_000);
  assert.equal(s.searches, 0);
  at.hidden = false;
  await pass(4000);
  s.alive = async () => { at.session = null; return false; };
  await pass(4000);
  assert.equal(revived.length, 0);
});

test("a line that gave up sending is revived without another search", async () => {
  const { s, revived, pass } = setUp();
  s.sender.disconnected = true;
  await pass(2000);
  assert.equal(s.searches, 0);
  assert.equal(revived.length, 1);
});
