import { test } from "node:test";
import assert from "node:assert/strict";
import { esxFile } from "./support/esx-file.mjs";
import { parseEsxFile } from "../src/esx-file.mjs";
import { soundFacts } from "../src/sample-catalog.mjs";
import { recordFields, wavChunks } from "../src/sample-file.mjs";

const ramp = (frames, by) => Int16Array.from({ length: frames }, (_, i) => ((i * by) % 65536) - 32768);
const pcmOf = wav => { const { data } = wavChunks(wav); return new Int16Array(wav.slice(data.at, data.at + data.size).buffer); };

test("the samples of an ESX-1 come out with their exact audio, mono and stereo, cut to start and end", () => {
  const [kick, wide] = parseEsxFile(esxFile([{ name: "Kick", audio: [ramp(900, 71)], start: 10, end: 799 }, { name: "Wide", audio: [ramp(500, 131), ramp(500, 257)] }]));
  assert.deepEqual([kick.name, kick.channels, kick.rate, kick.tune, kick.problem], ["Kick", 1, 44100, 0, null]);
  assert.ok(Buffer.from(pcmOf(kick.entry()).buffer).equals(Buffer.from(ramp(900, 71).slice(10, 800).buffer)));
  assert.deepEqual([wide.name, wide.channels], ["Wide", 2]);
  const both = pcmOf(wide.entry());
  assert.equal(both.length, 1000);
  assert.ok(ramp(500, 131).every((x, i) => x === both[2 * i]) && ramp(500, 257).every((x, i) => x === both[2 * i + 1]));
});

test("a sample plays at the pitch the ESX-1 gives it: its own rate, or the rate its tuning makes, the highest with TUNE", () => {
  const audio = [ramp(100, 9)];
  const rows = parseEsxFile(esxFile([{ name: "32k", audio, rate: 32000, tuning: [0x85, 55] }, { name: "Low", audio, tuning: [0x90, 0] }, { name: "High", audio, tuning: [12, 0] }]));
  assert.deepEqual(rows.map(s => [s.name, s.rate, s.tune]), [["32k", 32000, 0], ["Low", 17501, 0], ["High", 46722, 11]]);
  const heard = rows[2].rate * 2 ** (rows[2].tune / 12);
  assert.ok(Math.abs(heard - 88200) < 2, String(heard));
});

test("a loop keeps its loop start, a sample without one plays once", () => {
  const [once, loop] = parseEsxFile(esxFile([{ name: "Once", audio: [ramp(300, 5)] }, { name: "Loop", audio: [ramp(300, 5)], start: 20, loop: 120 }]));
  assert.equal(soundFacts(once.entry()).oneShot, true);
  const { record } = soundFacts(loop.entry());
  assert.equal(recordFields(record).oneShot, false);
  const at = i => new DataView(record.buffer, record.byteOffset).getUint32(i, true);
  assert.deepEqual([at(44), at(48)], [200, 558]);
});

test("another file is refused, and a cut one names the samples that are not whole", () => {
  assert.throws(() => parseEsxFile(new Uint8Array(0)), { message: /ESX-1/ });
  assert.throws(() => parseEsxFile(new Uint8Array(0x260000)), { message: /ESX-1/ });
  const file = esxFile([{ name: "Here", audio: [ramp(100, 5)] }, { name: "Gone", audio: [ramp(5000, 5)] }]);
  assert.deepEqual(parseEsxFile(file.slice(0, 0x250000 + 16 + 200)).map(s => [s.name, s.problem !== null]), [["Here", false], ["Gone", true]]);
});
