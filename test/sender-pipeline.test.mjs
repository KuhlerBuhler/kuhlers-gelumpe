import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { SimDevice } from "../src/device.mjs";
import { Sender } from "../src/sender.mjs";
import { BLECH, blechFileBegin, blechInfo, parseBlechInfo } from "../src/protocol.mjs";

// FILE READ STREAM and the BEGIN sent behind the DATA of the block before it (docs/messungen/2026-11-30-usb-schneller.md): the host
// side against the stand-in of the device, with the replies that do not come and the blocks that fail their CRC.

const bytesOf = n => Uint8Array.from({ length: n }, (_, i) => (i * 31 + (i >> 8)) & 255);

/** A sender wired to a SimDevice; `sent` is every request in order, `tamper(msg, index)` may change what goes out, `drop(reply, index)` loses an answer. */
function rig({ pipeline = true, flagged = pipeline, card = new Map(), drop = null, corruptReply = null, corruptOut = null, later = false } = {}) {
  const sim = new SimDevice({ blech: true, card, pipeline });
  const sent = [];
  const outstanding = [];
  let answers = 0, delivered = 0;
  const sender = new Sender({ channel: 9, timeouts: { search: 100, read: 100, ack: 40, quiet: 5, transport: 200, info: 100 }, send(msg) {
    const out = corruptOut ? corruptOut(msg, sent.length) ?? msg : msg;
    sent.push(Array.from(msg));
    outstanding.push(answers - delivered);
    const first = sim.handle(out);
    const all = first ? [first, ...sim.takeFollowUp()] : [];
    all.forEach(reply => {
      const index = answers++;
      if (drop?.(index, reply)) return;
      const data = corruptReply?.(index, reply) ?? reply;
      (later ? setTimeout : queueMicrotask)(() => { delivered++; sender.receive(data); });
    });
  } });
  sender.blech = { maxBlock: 4096, pipeline: flagged };
  const functions = () => sent.map(m => m[6]);
  return { sim, sender, sent, functions, outstanding };
}

/** A write of e2sFx.all that `signal` can stop between two blocks. */
const stoppable = (sender, bytes, onProgress, signal) =>
  sender.writeBlocks((at, part, crc) => blechFileBegin(sender.channel, (BLECH.FILE_FX | at) >>> 0, part.length, crc), bytes, undefined, onProgress, signal);

describe("FILE READ STREAM", () => {
  test("INFO says FLAG_PIPELINE when the device has it, and the stand-in without it is a firmware from before", () => {
    const flags = pipeline => parseBlechInfo(new SimDevice({ blech: true, card: new Map(), pipeline }).handle(blechInfo(9)), 9).flags;
    assert.ok(flags(true) & BLECH.FLAG_PIPELINE);
    assert.equal(flags(false) & BLECH.FLAG_PIPELINE, 0);
  });

  test("a file comes in streams of up to STREAM_MAX blocks, equal to what is on the card, and the rest as single reads", async () => {
    const data = bytesOf(4096 * 19 + 1000);
    const { sender, functions } = rig({ card: new Map([["SYSTEM.VSB", data]]) });
    const done = [];
    const got = await sender.fileRead(data.length, undefined, (at, total) => done.push([at, total]));
    assert.deepEqual(got, data);
    assert.deepEqual(functions().filter(f => f === BLECH.FILE_READ_STREAM).length, 3, "8 + 8 + 3 blocks");
    assert.equal(functions().filter(f => f === BLECH.FILE_READ).length, 1, "the short block at the end on its own");
    assert.deepEqual(done.at(-1), [data.length, data.length]);
    assert.ok(done.every(([at]) => at > 0));
  });

  test("a device without the flag is read block by block as before", async () => {
    const data = bytesOf(4096 * 5);
    const { sender, functions } = rig({ pipeline: false, card: new Map([["SYSTEM.VSB", data]]) });
    assert.deepEqual(await sender.fileRead(data.length), data);
    assert.deepEqual(functions(), new Array(5).fill(BLECH.FILE_READ));
  });

  test("ORIGINAL.BIN, e2sFx.all and the sample file go the same way", async () => {
    const data = bytesOf(4096 * 4 + 17);
    const { sender } = rig({ card: new Map([["ORIGINAL.BIN", data], ["e2sFx.all", data], ["e2sSample.all", data]]) });
    assert.deepEqual(await sender.fileRead(data.length, undefined, null, true), data);
    assert.deepEqual(await sender.fxFileRead(0, data.length), data);
    assert.deepEqual(await sender.sampleFileRead(0, data.length, undefined), data);
    assert.deepEqual(await sender.sampleFileRead(5000, 9000, undefined), data.subarray(5000, 14000));
  });

  test("a stream that runs into the end of the file stops there at once, without waiting for answers that do not come", async () => {
    const data = bytesOf(10000);
    const { sender, functions } = rig({ card: new Map([["e2sSample.all", data]]) });
    const started = Date.now();
    const got = await sender.sampleFileRead(0, 4096 * 8, undefined);
    assert.deepEqual(got, data);
    assert.ok(Date.now() - started < 1000, "no timeout was waited for");
    assert.equal(functions().filter(f => f === BLECH.FILE_READ_STREAM).length, 1);
  });

  test("a block whose CRC is wrong is asked for again on its own, the others stay", async () => {
    const data = bytesOf(4096 * 6);
    const { sender, functions } = rig({
      card: new Map([["SYSTEM.VSB", data]]),
      corruptReply: (index, reply) => (index === 2 ? reply.map((b, i) => (i === 40 ? b ^ 1 : b)) : null),
    });
    assert.deepEqual(await sender.fileRead(data.length), data);
    assert.equal(functions().filter(f => f === BLECH.FILE_READ_STREAM).length, 1);
    assert.equal(functions().filter(f => f === BLECH.FILE_READ).length, 1);
  });

  test("an answer that never comes ends the stream, the missing blocks are read one by one, and streams are not tried again", async () => {
    const data = bytesOf(4096 * 12);
    const { sender, sent, functions } = rig({ card: new Map([["SYSTEM.VSB", data]]), drop: index => index === 3 });
    assert.deepEqual(await sender.fileRead(data.length), data);
    assert.equal(sender.blech.pipeline, false);
    assert.equal(functions().filter(f => f === BLECH.FILE_READ_STREAM).length, 1);
    assert.ok(functions().filter(f => f === BLECH.FILE_READ).length >= 9, `${functions()}`);
    assert.ok(sent.length > 1);
  });

  test("a refusal in the stream is the run's error, as with a single read", async () => {
    const { sender } = rig({ card: new Map() });
    await assert.rejects(() => sender.readBlocks(at => at, 0, 4096 * 4, undefined), e => e.status === BLECH.STATUS.FILE);
  });
});

describe("BEGIN sent behind the DATA before it", () => {
  const FILE_BEGIN = BLECH.FILE_BEGIN, DATA = BLECH.DATA;

  test("a PLUGIN BEGIN (plugin, boot menu and media files) goes out only after the answer to the DATA before it", async () => {
    // the firmware loses the name of a PLUGIN BEGIN queued behind a DATA and answers out of range (tools/patch/blech_sysex.py, S_REQ)
    const data = bytesOf(4096 * 3 + 100);
    for (const write of [
      s => s.bootFileWrite(data, "testttt", undefined),
      s => s.mediaFileWrite(data, "splash", true, undefined),
    ]) {
      const { sender, functions, outstanding } = rig({ later: true });
      await write(sender);
      const begins = functions().map((f, i) => [f, i]).filter(([f]) => f === BLECH.PLUGIN_BEGIN);
      assert.equal(begins.length, 4);
      assert.deepEqual(begins.map(([, i]) => outstanding[i]), [0, 0, 0, 0], "no answer was still on its way when a PLUGIN BEGIN went out");
    }
  });

  test("a plugin file is written the same way", async () => {
    const { sender } = rig();
    let named;
    sender.writeBlocks = async (...args) => { named = args[5]; };
    await sender.pluginWrite(bytesOf(10), "Test-A", undefined);
    assert.equal(named, true);
  });

  test("the boot menu file written over a device with FLAG_PIPELINE is on the card whole", async () => {
    const data = bytesOf(4096 * 3 + 100);
    const { sim, sender } = rig();
    await sender.bootFileWrite(data, "testttt", undefined);
    assert.deepEqual(sim.card.get("testttt.VSB"), data);
  });

  test("FILE BEGIN still goes ahead", async () => {
    const { sender, functions, outstanding } = rig({ later: true });
    await sender.fileWrite(bytesOf(4096 * 3), undefined, () => {});
    const begins = functions().map((f, i) => [f, i]).filter(([f]) => f === FILE_BEGIN);
    assert.ok(begins.slice(1).every(([, i]) => outstanding[i] > 0), `${begins.map(([, i]) => outstanding[i])}`);
  });

  test("the next BEGIN follows each DATA at once, and the file on the card is what was sent", async () => {
    const data = bytesOf(4096 * 4 + 300);
    const { sim, sender, functions } = rig();
    await sender.fileWrite(data, undefined, () => {});
    assert.deepEqual(sim.card.get("SYSTEM.VSB"), data);
    assert.deepEqual(functions(), [FILE_BEGIN, DATA, FILE_BEGIN, DATA, FILE_BEGIN, DATA, FILE_BEGIN, DATA, FILE_BEGIN, DATA]);
    // the same count as before, but only the first BEGIN is waited for before its DATA goes out
  });

  test("the order of the messages is the one a device without the flag sees where it has none", async () => {
    const data = bytesOf(4096 * 3);
    const { sim, sender, functions } = rig({ pipeline: false });
    await sender.fileWrite(data, undefined, () => {});
    assert.deepEqual(sim.card.get("SYSTEM.VSB"), data);
    assert.deepEqual(functions(), [FILE_BEGIN, DATA, FILE_BEGIN, DATA, FILE_BEGIN, DATA]);
  });

  test("the plugin, effect and sample writes use it too", async () => {
    const data = bytesOf(4096 * 3 + 5);
    const { sim, sender } = rig();
    await sender.fxFileWrite(data);
    assert.deepEqual(sim.card.get("e2sFx.all"), data);
    await sender.sampleFileWrite(0, data, undefined);
    assert.deepEqual(sim.card.get("e2sSample.all"), data);
  });

  test("a DATA that fails its CRC is sent again from its own BEGIN, which replaces the one sent ahead", async () => {
    const data = bytesOf(4096 * 3);
    let damaged = false;
    const { sim, sender } = rig({
      corruptOut: msg => {
        if (damaged || msg[6] !== DATA) return null;
        damaged = true;
        return msg.map((b, i) => (i === 100 ? (b ^ 1) & 0x7f : b));
      },
    });
    await sender.fileWrite(data);
    assert.deepEqual(sim.card.get("SYSTEM.VSB"), data);
    assert.ok(damaged);
  });

  test("a write that stops after a BEGIN was sent ahead leaves the blocks that were written and nothing else", async () => {
    const data = bytesOf(4096 * 5);
    const { sim, sender } = rig();
    const abort = new AbortController();
    await assert.rejects(() => stoppable(sender, data, (at) => { if (at >= 4096 * 2) abort.abort(); }, abort.signal), e => e.name === "AbortError");
    assert.deepEqual(sim.card.get("e2sFx.all"), data.subarray(0, 4096 * 2));
    // a new run makes the file anew from offset 0
    await stoppable(sender, data.subarray(0, 5000));
    assert.deepEqual(sim.card.get("e2sFx.all"), data.subarray(0, 5000));
  });

  test("a BEGIN answer that does not come is not waited for forever: the next block declares itself", async () => {
    const data = bytesOf(4096 * 3);
    let beginAnswers = 0;
    const { sim, sender } = rig({ drop: (index, reply) => reply[6] === BLECH.R_FILE_BEGIN && ++beginAnswers === 2 });
    await sender.fileWrite(data);
    assert.deepEqual(sim.card.get("SYSTEM.VSB"), data);
  });
});

test("tools/device/usbfile.py reads in streams, writes with the BEGIN ahead and falls back to block by block", () => {
  const run = spawnSync("python3", ["-m", "unittest", "test_usbfile"], { cwd: new URL("../tools/device/", import.meta.url), encoding: "utf8" });
  assert.equal(run.status, 0, run.stderr);
});

describe("TRANSFER, the total for the box on the device's display", () => {
  const announced = (options = {}) => {
    const r = rig(options);
    r.sender.blech.transfer = true;
    return r;
  };

  test("the total goes out before the first block, once, and not to a device without FLAG_TRANSFER", async () => {
    const flags = transfer => parseBlechInfo(new SimDevice({ blech: true, card: new Map(), transfer }).handle(blechInfo(9)), 9).flags;
    assert.ok(flags(true) & BLECH.FLAG_TRANSFER);
    assert.equal(flags(false) & BLECH.FLAG_TRANSFER, 0);
    const data = bytesOf(4096 * 3 + 5);
    const now = announced();
    await now.sender.fileWrite(data, undefined, () => {});
    assert.deepEqual(now.sim.transfers, [data.length]);
    assert.equal(now.functions()[0], BLECH.TRANSFER);
    assert.deepEqual(now.sim.card.get("SYSTEM.VSB"), data);
    const before = rig();
    await before.sender.fileWrite(data, undefined, () => {});
    assert.ok(!before.functions().includes(BLECH.TRANSFER));
  });

  test("a write that is stopped says 0, and several writes in one transfer announce one total", async () => {
    const { sim, sender } = announced();
    const abort = new AbortController();
    await assert.rejects(() => stoppable(sender, bytesOf(4096 * 5), () => abort.abort(), abort.signal), e => e.name === "AbortError");
    assert.deepEqual(sim.transfers, [4096 * 5, 0]);
    sim.transfers.length = 0;
    await sender.transfer(700, undefined, async () => {
      await sender.sampleFileWrite(0, bytesOf(400), undefined);
      await sender.sampleFileWrite(400, bytesOf(300), undefined);
    });
    assert.deepEqual(sim.transfers, [700]);
    await sender.sampleFileWrite(0, bytesOf(10), undefined);
    assert.deepEqual(sim.transfers, [700, 10], "the next write announces its own again");
  });

  test("a lost answer to it does not stop the write", async () => {
    const data = bytesOf(5000);
    const { sim, sender } = announced({ drop: index => index === 0 });
    await sender.fileWrite(data, undefined, () => {});
    assert.deepEqual(sim.card.get("SYSTEM.VSB"), data);
  });

  /** A rig whose device also shows reads, with `data` as the update file and the effect file. */
  const reading = data => {
    const r = announced({ card: new Map([["SYSTEM.VSB", data], ["e2sFx.all", data]]) });
    r.sender.blech.transferRead = true;
    return r;
  };

  test("a whole file that is read is announced with TRANSFER_READ, and only to a device with FLAG_TRANSFER_READ", async () => {
    const flags = options => parseBlechInfo(new SimDevice({ blech: true, card: new Map(), ...options }).handle(blechInfo(9)), 9).flags;
    assert.ok(flags({}) & BLECH.FLAG_TRANSFER_READ);
    assert.equal(flags({ transferRead: false }) & BLECH.FLAG_TRANSFER_READ, 0);
    const data = bytesOf(4096 * 3 + 5);
    const total = data.length + BLECH.TRANSFER_READ;
    const now = reading(data);
    assert.deepEqual(await now.sender.fileRead(data.length), data);
    assert.deepEqual(now.sim.transfers, [total]);
    assert.equal(now.functions()[0], BLECH.TRANSFER);
    assert.deepEqual(await now.sender.fxFileReadWhole(data.length), data);
    assert.deepEqual(now.sim.transfers, [total, total]);
    const before = reading(data);
    before.sender.blech.transferRead = false;
    await before.sender.fileRead(data.length);
    assert.ok(!before.functions().includes(BLECH.TRANSFER));
  });

  test("a size, a piece of a file and a file of one block are not announced", async () => {
    const { sim, sender } = reading(bytesOf(4096));
    await sender.fxFileSize();
    await sender.fxFileRead(0, 100);
    await sender.fileRead(4096);
    assert.deepEqual(sim.transfers, []);
  });

  test("a read that is stopped or fails says 0, one inside a transfer announces nothing of its own", async () => {
    const data = bytesOf(4096 * 20);
    const { sim, sender } = reading(data);
    const total = data.length + BLECH.TRANSFER_READ;
    await assert.rejects(() => sender.fileRead(data.length, undefined, () => { throw new Error("stop"); }), /stop/);
    assert.deepEqual(sim.transfers, [total, 0]);
    sim.transfers.length = 0;
    await assert.rejects(() => sender.fileRead(data.length + 4096));
    assert.deepEqual(sim.transfers, [total + 4096, 0]);
    sim.transfers.length = 0;
    await sender.transferRead(data.length, undefined, () => sender.fileRead(data.length));
    assert.deepEqual(sim.transfers, [total]);
  });
});
