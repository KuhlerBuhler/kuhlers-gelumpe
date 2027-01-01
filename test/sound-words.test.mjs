import { test } from "node:test";
import assert from "node:assert/strict";
import de from "../site/app/i18n-de.mjs";
import { LOOPS, SHOTS, STYLES, WORDS, describeSound, nameSound, usualSeconds, wordsFor } from "../src/sound-words.mjs";

const none = { ids: [], own: [] };
const pick = (...ids) => ({ ids, own: [] });
const t = key => de[key];

test("every word a sound offers exists, and words that exclude each other do so both ways", () => {
  for (const { id, words } of [...SHOTS, ...LOOPS]) assert.ok(wordsFor({ words }).every(Boolean), id);
  for (const { id, not } of WORDS) if (not) assert.equal(WORDS.find(w => w.id === not).not, id);
  for (const { name, label } of [...SHOTS, ...LOOPS, ...STYLES, ...WORDS]) assert.ok(name ?? de[label], label);
});

test("a one-shot is described as a sound effect, a loop as an instrument with genre and tempo", () => {
  const shot = { mode: "shot", kind: pick("kick"), styles: none, words: none, bpm: 140 };
  assert.equal(describeSound(shot), "TrackType: SFX, a single kick drum one-shot");
  assert.equal(nameSound(shot, t), "Kick");
  const loop = { mode: "loop", kind: pick("melody"), styles: { ids: ["acid"], own: ["ska"] }, words: { ids: ["dark"], own: ["flute"] }, bpm: 140 };
  assert.equal(describeSound(loop), "TrackType: Instrument, Genre: Acid Techno, Genre: Ska, a solo synth melody loop, dark, flute, 140 BPM");
  assert.equal(nameSound(loop, t), "Melodie · Acid ska · dunkel, flute · 140 BPM");
  assert.match(describeSound({ ...loop, kind: pick("track") }), /^TrackType: Music, VocalType: Instrumental, /);
});

test("a loop starts with four bars, a one-shot with its own length", () => {
  const loop = { mode: "loop", kind: pick("drums"), styles: none, words: none, bpm: 120 };
  assert.equal(usualSeconds(loop, 30), 8);
  assert.equal(usualSeconds({ ...loop, mode: "shot", kind: pick("pad") }, 30), 6);
  assert.equal(usualSeconds({ ...loop, mode: "shot", kind: { ids: [], own: ["gong"] } }, 30), 2);
});
