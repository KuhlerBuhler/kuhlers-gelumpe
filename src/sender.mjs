/**
 * Sends planned steps to a device, one at a time.
 *
 * Each step waits for its answer before the next goes out. No answer within
 * the waiting time is a result, not a reason to try again: on the device,
 * silence stands for every kind of no, and a blind repeat of a half-arrived
 * write makes things worse. After an abort the caller reads back what
 * arrived and decides.
 *
 * Only a reply of the kind the step asked for counts as its answer. A late
 * reply to an earlier, timed-out step is dropped, and after a timeout the
 * next step waits until the line has been quiet for a moment, so a reply can
 * never be taken for the answer to the step after it.
 */
import { checkReadGuard } from "./guards.mjs";
import * as P from "./protocol.mjs";
import { refuseSteps } from "./protect.mjs";
import { syxDec } from "./bytes.mjs";
import EXEC from "../data/exec.mjs";
import { isText, text, TextError } from "./text.mjs";

/**
 * Waiting times in milliseconds. Measured over USB on Linux
 * (measure:2026-10-08/geraeteprotokoll): search 2.4 ms, a 16 KiB read 81 ms,
 * a small RAM write acknowledged after 187 ms at most, a pattern dump after
 * 183 ms. The limits keep a wide margin, because those are no worst cases
 * under load and nothing was measured over DIN, in Chrome or on Windows; a
 * pattern over DIN takes about six seconds by calculation. A 16 KiB flash
 * block took 105 ms on average (measure:2026-10-09/flash-dump). Global, quiet
 * and transport are not measured.
 */
export const TIMEOUTS = { search: 1500, read: 3000, ack: 3000, pattern: 12000, global: 3000, flash: 12000, quiet: 300, info: 400, transport: 3000 };

/**
 * A BLECH block is answered within the time of the line it travels on: the usual waiting time and 0.4 ms for every byte, which is
 * the DIN line (31250 baud, 0.37 ms per byte once the packing is counted). Over USB it is far less; nothing was measured on the device yet.
 */
const LINE_MS_PER_BYTE = 0.4;
/** How often a block whose CRC did not match is sent again before the run fails. Nothing is ever sent again after a timeout. */
export const BLECH_RETRIES = 2;
/** The FatFs results a FILE READ carries with status 6 when the file, or its folder, is not on the card. */
const FR_NO_FILE = 4;
const FR_NO_PATH = 5;

/** The command readBlocks reads with: FILE READ and FILE READ STREAM, on the files a selector names. */
const UPDATE_FILE = { kind: "blech-file-read", one: P.blechFileRead, many: P.blechFileReadStream, parse: P.parseBlechFileRead, ends: P.fileReadEnds };
/** The same for one file of the card by its path (CARD READ, FLAG_CARD). */
const cardFile = path => {
  const many = (channel, offset, length, count, model) => P.blechCard(channel, P.BLECH.CARD_OP.READ, path, { a: offset, b: length, c: count, model });
  return { kind: "blech-card", one: (channel, offset, length, model) => many(channel, offset, length, 1, model), many, parse: P.parseBlechCardRead, ends: P.cardReadEnds };
};
/** How long an operation on the card may take: a large file's clusters are freed one by one, and a full card is searched for a free one. */
const CARD_MS = 20000;

/** What a failure says: an error's text, or its message when it has none (an error of the port or the browser). */
export const textOf = e => e?.text ?? e?.message ?? String(e);

/** `message` is a text (src/text.mjs), or a string that comes from elsewhere and is shown as it is. */
export class SendError extends TextError {
  constructor(kind, message, details = {}) {
    super(...(isText(message) ? [message.key, message.vars] : [String(message)]));
    if (!isText(message)) this.text = message;
    this.name = "SendError";
    this.kind = kind;
    Object.assign(this, details);
  }
}

export class Sender {
  /**
   * @param {object} io
   * @param {(msg: number[]) => void | Promise<void>} io.send hands one message to the port
   * @param {number} [io.channel]
   * @param {object} [io.timeouts]
   */
  constructor({ send, channel = null, timeouts = TIMEOUTS }) {
    this.send = send;
    this.channel = channel;
    this.timeouts = { ...TIMEOUTS, ...timeouts };
    this.waiting = null;
    this.disconnected = false;
    this.unsynced = false;
    this.lastHeard = 0;
    /** When any message came last, clock and knobs included: a sign that the port lives (site/app/silence-check.mjs). */
    this.heardAt = Date.now();
    this.stray = 0;
    /** While a request has several answers or several requests are on the line (pipeOpen): the answers in the order they came. */
    this.pipe = null;
    /** Set by the session when the device answers BLECH's commands: { maxBlock, flash, exec }. Reads and writes then go as BLECH blocks. */
    this.blech = null;
    this.build = null;
  }

  /** Whether a reply is the kind of answer a step waits for. */
  accepts(step, data) {
    const kind = P.classify(data, this.channel);
    const want = step.expect.kind;
    if (want === "search") return kind === "search";
    if (want === "ack") return kind === "ack";
    if (want === "flash") return kind === "read";
    return kind === want;
  }

  /** Feed every incoming MIDI message here. Clock and active sensing are dropped. */
  receive(data) {
    this.heardAt = Date.now();
    if (P.isRealtime(data) || data[0] !== 0xf0) return;
    this.lastHeard = Date.now();
    if (this.pipe) {
      const kind = P.classify(data, this.channel);
      if (this.pipe.open && kind !== "search" && kind !== "other") {
        this.pipe.queue.push({ kind, data: Array.from(data) });
        this.pipe.wake?.();
      } else this.stray++;
      return;
    }
    const w = this.waiting;
    if (!w || w.phase === "quiet" || w.reply || !this.accepts(w.step, data)) { this.stray++; return; }
    w.reply = Array.from(data);
    if (w.phase === "reply") w.finish(null, w.reply);
  }

  /** The port went away. Whatever is waiting fails now instead of at its timeout. */
  disconnect() {
    this.disconnected = true;
    this.waiting?.finish(new SendError("disconnected", text("sender.unplugged")));
    this.pipe?.wake?.();
  }

  async exchange(step) {
    if (this.disconnected) throw new SendError("disconnected", text("sender.noDevice"));
    if (this.waiting) throw new SendError("busy", text("sender.busy"));
    return new Promise((resolve, reject) => {
      const w = { step, phase: "quiet", reply: null, timer: null, finish: (error, reply) => {
        if (this.waiting !== w) return;
        clearTimeout(w.timer);
        this.waiting = null;
        if (error) reject(error);
        else resolve(reply);
      } };
      this.waiting = w;
      const failed = error => {
        if (this.waiting !== w) return;
        this.unsynced = true;
        w.finish(new SendError("send", textOf(error)));
      };
      const sent = () => {
        if (this.waiting !== w) return;
        clearTimeout(w.timer);
        if (step.expect.kind === "none") { w.finish(null, null); return; }
        if (w.reply) { w.finish(null, w.reply); return; }
        w.phase = "reply";
        const wanted = step.expect.timeout ?? step.expect.kind;
        const ms = typeof wanted === "number" ? wanted : this.timeouts[wanted];
        w.timer = setTimeout(() => {
          if (this.waiting !== w) return;
          this.unsynced = true;
          w.finish(new SendError("timeout", text("sender.timeout", { ms })));
        }, ms);
      };
      const send = () => {
        w.phase = "send";
        const ms = this.timeouts.transport + Math.ceil(step.msg.length * LINE_MS_PER_BYTE);
        w.timer = setTimeout(() => {
          if (this.waiting !== w) return;
          this.unsynced = true;
          this.disconnected = true;
          w.finish(new SendError("send-timeout", text("sender.sendTimeout", { ms })));
        }, ms);
        try { Promise.resolve(this.send(step.msg)).then(sent, failed); }
        catch (error) { failed(error); }
      };
      const quiet = () => {
        if (this.waiting !== w) return;
        const ms = this.timeouts.quiet;
        if (Date.now() - this.lastHeard < ms) { w.timer = setTimeout(quiet, ms); return; }
        this.unsynced = false;
        send();
      };
      if (this.unsynced) {
        this.lastHeard = Math.max(this.lastHeard, Date.now());
        quiet();
      } else send();
    });
  }

  /** Check and decode an answer for what the step asked. */
  decode(step, reply) {
    switch (step.expect.kind) {
      case "none": return null;
      case "search": return P.parseSearch(reply);
      case "ack": return P.parseAck(reply, this.channel, step.expect.func);
      case "read": return P.parseReadRam(reply, this.channel, step.expect.length);
      case "flash": return P.parseReadFlash(reply, this.channel, step.expect.length);
      case "pattern": return P.parsePatternDump(reply, this.channel);
      case "stored-pattern": return P.parseStoredPattern(reply, this.channel, step.expect.model);
      case "global": return P.parseGlobalDump(reply, this.channel, step.expect.model);
      default: throw new Error(`unknown expectation ${step.expect.kind}`);
    }
  }

  /** One BLECH message and the one reply of its kind; a timeout is not retried. */
  blechExchange(msg, kind, bytes = 0) {
    return this.exchange({ msg, expect: { kind, timeout: kind === "blech-info" ? "info" : this.timeouts.ack + Math.ceil(bytes * LINE_MS_PER_BYTE) } });
  }

  /**
   * Opens the line for a request with several answers (FILE READ STREAM) or for requests sent one right behind the other (the BEGIN of the
   * next block behind the DATA of this one), which the firmware allows where INFO has FLAG_PIPELINE. Until pipeClose nothing else is sent
   * and every BLECH answer is kept in order for pipeReply. After a timeout the line is let quiet first, as exchange does.
   */
  async pipeOpen() {
    if (this.disconnected) throw new SendError("disconnected", text("sender.noDevice"));
    if (this.waiting || this.pipe) throw new SendError("busy", text("sender.busy"));
    const pipe = { queue: [], wake: null, open: false };
    this.pipe = pipe;
    while (this.unsynced) {
      const left = this.timeouts.quiet - (Date.now() - this.lastHeard);
      if (left <= 0) { this.unsynced = false; break; }
      await new Promise(resolve => setTimeout(resolve, left));
    }
    pipe.open = true;
  }

  pipeClose() { this.pipe = null; }

  /** One message onto the line, without waiting for an answer. */
  async pipeSend(msg) {
    const ms = this.timeouts.transport + Math.ceil(msg.length * LINE_MS_PER_BYTE);
    let timer;
    try {
      await Promise.race([Promise.resolve(this.send(msg)), new Promise((_, reject) => { timer = setTimeout(() => reject(new SendError("send-timeout", text("sender.sendTimeout", { ms }))), ms); })]);
    } catch (e) {
      this.unsynced = true;
      if (e instanceof SendError) { this.disconnected = true; throw e; }
      throw new SendError("send", textOf(e));
    } finally { clearTimeout(timer); }
  }

  /** The next answer of `kind` that came or comes within `ms`; a timeout is thrown as exchange throws it and is not repeated. */
  async pipeReply(kind, ms) {
    const pipe = this.pipe;
    const deadline = Date.now() + ms;
    for (;;) {
      if (this.disconnected) throw new SendError("disconnected", text("sender.unplugged"));
      const at = pipe.queue.findIndex(r => r.kind === kind);
      if (at >= 0) return pipe.queue.splice(at, 1)[0].data;
      const left = deadline - Date.now();
      if (left <= 0) {
        this.unsynced = true;
        throw new SendError("timeout", text("sender.timeout", { ms }));
      }
      await new Promise(resolve => {
        const timer = setTimeout(resolve, left);
        pipe.wake = () => { clearTimeout(timer); resolve(); };
      });
    }
  }

  /**
   * One FILE READ STREAM request and its answers: `count` blocks of `length` bytes, or fewer where one says no or comes up short (the
   * end of the file) or where the line goes quiet after the first. The first answer is waited for as any other; a request that gets
   * none is the usual timeout.
   */
  async streamRead(msg, count, length, model, file = UPDATE_FILE) {
    await this.pipeOpen();
    const replies = [];
    try {
      await this.pipeSend(msg);
      const ms = this.timeouts.ack + Math.ceil(length * LINE_MS_PER_BYTE);
      while (replies.length < count) {
        let reply;
        try { reply = await this.pipeReply(file.kind, ms); }
        catch (e) {
          if (replies.length && e.kind === "timeout") break;
          throw e;
        }
        replies.push(reply);
        if (file.ends(reply, this.channel, length, model)) break;
      }
    } finally { this.pipeClose(); }
    return replies;
  }

  /** What the device says about its BLECH commands, or null when it does not answer them (a timeout is the answer of a device without them). */
  async blechInfo(model) {
    try { return P.parseBlechInfo(await this.blechExchange(P.blechInfo(this.channel, model), "blech-info"), this.channel, model); }
    catch (e) {
      // A late INFO reply cannot be taken for another step's answer (kinds differ), so no quiet wait is needed.
      if (e instanceof SendError && e.kind === "timeout") { this.unsynced = false; return null; }
      throw e;
    }
  }

  /** A failed attempt as the run reports it: a refusal is the device's rule, anything else a reply that was wrong. */
  blechFailure(e, what) {
    if (!(e instanceof P.BlechError)) return e;
    const refused = e.status === P.BLECH.STATUS.REFUSED || e.status === P.BLECH.STATUS.RANGE;
    return new SendError(refused ? "protected" : e.retry ? "crc" : "verify", e.text, { status: e.status, code: e.code, what });
  }

  /** Whole attempts with a CRC that did not fit are repeated, the first other failure ends it. */
  async blechAttempts(what, attempt) {
    for (let n = 0; ; n++) {
      try { return await attempt(); }
      catch (e) {
        if (!(e instanceof P.BlechError) || !e.retry || n >= BLECH_RETRIES) {
          const error = this.blechFailure(e, what);
          if (error.kind === "crc") error.text = text("sender.crcTries", { error: e.text, tries: n + 1 });
          throw error;
        }
      }
    }
  }

  /** `length` bytes at `addr` in blocks of the device's largest size, each checked against its CRC. */
  async blechRead(addr, length) {
    const out = new Uint8Array(length);
    const max = this.blech.maxBlock;
    for (let at = 0; at < length; at += max) {
      const n = Math.min(max, length - at);
      out.set(await this.blechAttempts("read", async () =>
        P.parseBlechRead(await this.blechExchange(P.blechRead(this.channel, addr + at, n, this.blech.model), "blech-read", n), this.channel, n, this.blech.model)), at);
    }
    return out;
  }

  /** Bytes to `addr`: BEGIN says where and what CRC, DATA carries them, and the device answers with the CRC it read back. */
  async blechWrite(addr, bytes) {
    const max = this.blech.maxBlock;
    for (let at = 0; at < bytes.length; at += max) {
      const part = bytes.subarray(at, Math.min(at + max, bytes.length));
      const crc = P.crc32(part);
      await this.blechAttempts("write", async () => {
        P.parseBlechBegin(await this.blechExchange(P.blechBegin(this.channel, addr + at, part.length, crc, this.blech.model), "blech-begin"), this.channel, this.blech.model);
        P.parseBlechData(await this.blechExchange(P.blechData(this.channel, part, this.blech.model), "blech-data", part.length), this.channel, crc, this.blech.model);
      });
    }
    return P.ackFor(this.channel);
  }

  /** `length` bytes of the flash at `addr`, in pieces of FLASH_MAX bytes, each checked against its CRC. */
  async blechFlash(addr, length) {
    const out = new Uint8Array(length);
    for (let at = 0; at < length; at += P.BLECH.FLASH_MAX) {
      const n = Math.min(P.BLECH.FLASH_MAX, length - at);
      out.set(await this.blechAttempts("read", async () =>
        P.parseBlechFlash(await this.blechExchange(P.blechFlash(this.channel, addr + at, n, this.blech.model), "blech-flash", n), this.channel, n, this.blech.model)), at);
    }
    return out;
  }

  /**
   * Runs the code at `addr` through EXEC. BLECH's EXEC clears the instruction cache itself, so the step that runs the firmware's
   * own routine for it is answered here. The code must return 1, as with Hacktribe's execute, whose answer came only then.
   */
  async blechExecute(addr) {
    if (addr === EXEC.icache.addr) return P.ackFor(this.channel);
    const { result } = await this.blechAttempts("execute", async () => P.parseBlechExec(await this.blechExchange(P.blechExec(this.channel, addr, 0, this.blech.model), "blech-exec"), this.channel, this.blech.model));
    if (result !== 1) throw new SendError("reply", text("sender.execResult", { addr: addr.toString(16), result }));
    return P.ackFor(this.channel);
  }

  /** A read, flash read or execute step through BLECH's commands where the device has them; null where it does not. */
  blechStep(sent) {
    if (sent?.kind === "read-ram") return this.blechRead(sent.addr, sent.length);
    if (sent?.kind === "read-flash" && this.blech.flash) return this.blechFlash(sent.addr, sent.length);
    if (sent?.kind === "execute" && this.blech.exec) return this.blechExecute(sent.addr);
    return null;
  }

  /**
   * The size of a file of the update folder on the card (`other`: ORIGINAL.BIN, else SYSTEM.VSB); 0 when there is none. A firmware
   * from before 1.4.6 sends no FatFs result with status 6 (code 0) and so cannot tell a missing file from a card error; there it
   * counts as none, as it did before, or the first update over USB from such a firmware could never start.
   */
  async fileSize(model, other = false) {
    const at = other ? P.BLECH.FILE_OTHER : 0;
    try {
      return (await this.blechAttempts("read", async () => P.parseBlechFileRead(await this.blechExchange(P.blechFileRead(this.channel, at, 0, model), "blech-file-read"), this.channel, 0, model))).size;
    } catch (e) {
      if (e instanceof SendError && e.status === P.BLECH.STATUS.FILE && (!e.code || e.code === FR_NO_FILE || e.code === FR_NO_PATH)) return 0;
      throw e;
    }
  }

  /**
   * `length` bytes of a file from `at`, in blocks of the device's largest size, each checked against its CRC; `select(offset)` is the FILE
   * offset word of the file (its selector bits and the offset). Where INFO has FLAG_PIPELINE, whole blocks come several to a request
   * (FILE READ STREAM), without a wait for the host between them; a block whose CRC is wrong is asked for again on its own, and a stream
   * that goes quiet is given up for the rest of the run. Fewer bytes come back at the end of the file where `endOk`, else it is an error.
   * `onProgress(done, total)`. `file` is the command the blocks are read with, `signal` (an AbortSignal) stops between two requests.
   */
  async readBlocks(select, at, length, model, onProgress, endOk = false, { file = UPDATE_FILE, signal } = {}) {
    const out = new Uint8Array(length);
    const max = this.blech.maxBlock;
    let got = 0;
    const single = n => this.blechAttempts("read", async () =>
      file.parse(await this.blechExchange(file.one(this.channel, select(at + got), n, model), file.kind, n), this.channel, n, model));
    // takes a block in; true when the file ended in it
    const take = (r, n) => {
      if (r.offset !== at + got || (r.bytes.length !== n && !(endOk && r.bytes.length < n))) throw new SendError("reply", text("sender.fileRead", { got: r.bytes.length, offset: r.offset, want: n, at: at + got }));
      out.set(r.bytes, got);
      got += r.bytes.length;
      onProgress?.(got, length);
      return r.bytes.length < n;
    };
    for (let ended = false; got < length && !ended;) {
      signal?.throwIfAborted();
      const whole = Math.floor((length - got) / max);
      if (this.blech.pipeline && whole >= 2) {
        const count = Math.min(P.BLECH.STREAM_MAX, whole);
        const replies = await this.streamRead(file.many(this.channel, select(at + got), max, count, model), count, max, model, file);
        let gap = false;
        for (const reply of replies) {
          let r;
          try { r = file.parse(reply, this.channel, max, model); }
          catch (e) {
            if (!(e instanceof P.BlechError) || !e.retry) throw this.blechFailure(e, "read");
            r = await single(max);
          }
          if (r.offset !== at + got) { gap = true; break; }
          if (take(r, max)) { ended = true; break; }
        }
        // an answer missing in the middle or at the end: the rest of the stream may still be on its way, so the line is let quiet before the next request
        if (!ended && (gap || replies.length < count)) {
          this.blech.pipeline = false;
          this.unsynced = true;
        }
        continue;
      }
      const n = Math.min(max, length - got);
      ended = take(await single(n), n);
    }
    return out.subarray(0, got);
  }

  /** The whole file, in blocks of the device's largest size, each checked against its CRC. `onProgress(done, total)`. */
  async fileRead(size, model, onProgress, other = false) {
    return this.transferRead(size, model, () => this.readBlocks(at => (other ? P.BLECH.FILE_OTHER : 0) | at, 0, size, model, onProgress));
  }

  /**
   * `bytes` in blocks of the device's largest size, each announced by the message `begin(at, part, crc)` makes and answered with the CRC the
   * device read back from the card. Where INFO has FLAG_PIPELINE the BEGIN of the next block goes out right behind the DATA of this one, so
   * the device has it queued when it is done with the block; the answer to it is kept for the next round. A block with a wrong CRC is
   * sent again from its own BEGIN, which replaces the one that was sent ahead. `signal` (an AbortSignal) stops it between two blocks.
   * `named`: the BEGIN is a PLUGIN BEGIN, which never goes ahead. The firmware takes a queued request into S_REQ, where the name lies over
   * S_MODE and S_RAW, and the DATA it waits behind writes both: the name is lost and the BEGIN answers out of range (tools/patch/blech_sysex.py, S_REQ).
   */
  async writeBlocks(begin, bytes, model, onProgress, signal, named = false) {
    return this.transfer(bytes.length, model, () => this.sendBlocks(begin, bytes, model, onProgress, signal, named));
  }

  /**
   * Runs `write`, which puts `total` bytes onto the card, with the total announced to the device's display before (TRANSFER, where INFO has
   * FLAG_TRANSFER) and the end when it stops early. A write inside another one announces nothing of its own. Only the display uses
   * it, so no answer or a wrong one stops nothing; a line that went quiet is left alone, the display gives up on its own.
   */
  async transfer(total, model, write) {
    return this.blech?.transfer ? this.announce(total, model, write) : write();
  }

  /**
   * The same for `read`, which reads a whole file of `total` bytes: the display shows it where INFO has FLAG_TRANSFER_READ. A file of
   * one block is not announced, its box would only flash.
   */
  async transferRead(total, model, read) {
    return this.blech?.transferRead && total > this.blech.maxBlock ? this.announce((total | P.BLECH.TRANSFER_READ) >>> 0, model, read) : read();
  }

  /** `run` between the announcement of `total` and, when it stops early, that of the end. */
  async announce(total, model, run) {
    if (this.announced) return run();
    const tell = n => this.blechExchange(P.blechTransfer(this.channel, n, model), "blech-transfer").catch(() => {});
    this.announced = true;
    try {
      await tell(total);
      return await run();
    } catch (e) {
      if (e.kind !== "timeout") await tell(0);
      throw e;
    } finally { this.announced = false; }
  }

  /** The blocks of writeBlocks, one after the other. */
  async sendBlocks(begin, bytes, model, onProgress, signal, named) {
    const max = this.blech.maxBlock;
    const blocks = [];
    for (let at = 0; at < bytes.length; at += max) {
      const part = bytes.subarray(at, Math.min(at + max, bytes.length));
      blocks.push({ at, part, crc: P.crc32(part) });
    }
    let declared = -1;
    for (let k = 0; k < blocks.length; k++) {
      signal?.throwIfAborted();
      const { at, part, crc } = blocks[k];
      const next = blocks[k + 1];
      await this.blechAttempts("write", async () => {
        if (declared !== k) P.parseBlechFileBegin(await this.blechExchange(begin(at, part, crc), "blech-file-begin"), this.channel, model);
        declared = -1;
        if (!next || !this.blech.pipeline || named) {
          P.parseBlechData(await this.blechExchange(P.blechData(this.channel, part, model), "blech-data", part.length), this.channel, crc, model);
          return;
        }
        let data, ahead = null;
        await this.pipeOpen();
        try {
          await this.pipeSend(P.blechData(this.channel, part, model));
          await this.pipeSend(begin(next.at, next.part, next.crc));
          data = await this.pipeReply("blech-data", this.timeouts.ack + Math.ceil(part.length * LINE_MS_PER_BYTE));
          try { ahead = await this.pipeReply("blech-file-begin", this.timeouts.ack); }
          catch (e) { if (e.kind !== "timeout") throw e; }
        } finally { this.pipeClose(); }
        P.parseBlechData(data, this.channel, crc, model);
        if (ahead) {
          P.parseBlechFileBegin(ahead, this.channel, model);
          declared = k + 1;
        }
      });
      onProgress?.(at + part.length, bytes.length);
    }
  }

  /** The bytes as the new file: the first block makes it anew, the others follow; the device reads every block back from the card. */
  async fileWrite(bytes, model, onProgress, other = false) {
    return this.writeBlocks((at, part, crc) => P.blechFileBegin(this.channel, (other ? P.BLECH.FILE_OTHER : 0) | at, part.length, crc, model), bytes, model, onProgress);
  }

  /** The bytes as the plugin file `name` on the card (KORG/blechtribe/Plugin/<name>.blech), in blocks, each read back from the card. */
  async pluginWrite(bytes, name, model, onProgress) {
    return this.writeBlocks((at, part, crc) => P.blechPluginBegin(this.channel, at, part.length, crc, name, model), bytes, model, onProgress, undefined, true);
  }

  /**
   * The bytes as KORG/blechtribe/System/<name>.VSB, a firmware file of the boot menu (FLAG_BOOT_FILES): PLUGIN BEGIN with FILE_OTHER, the first
   * block makes the file anew (and the folder when it is missing), every block is read back from the card with its CRC. `signal` stops it between two blocks.
   */
  async bootFileWrite(bytes, name, model, onProgress, signal) {
    return this.writeBlocks((at, part, crc) => P.blechPluginBegin(this.channel, (P.BLECH.FILE_OTHER | at) >>> 0, part.length, crc, name, model), bytes, model, onProgress, signal, true);
  }

  /** Deletes KORG/blechtribe/System/<name>.VSB: PLUGIN BEGIN with FILE_OTHER and length 0. A file that is not there is a card error. */
  async bootFileDelete(name, model) {
    await this.blechAttempts("write", async () => P.parseBlechFileBegin(await this.blechExchange(P.blechPluginBegin(this.channel, P.BLECH.FILE_OTHER, 0, 0, name, model), "blech-file-begin"), this.channel, model));
  }

  /**
   * The bytes as KORG/blechtribe/Media/<name>.bmp (`blla`: <name>.blla), a start image or a loading animation (FLAG_MEDIA_FILES): PLUGIN BEGIN
   * with FILE_MEDIA, the first block makes the file anew (and the folder when it is missing), every block is read back from the card with its CRC.
   */
  async mediaFileWrite(bytes, name, blla, model, onProgress, signal) {
    const selector = (P.BLECH.FILE_MEDIA | (blla ? P.BLECH.FILE_BLLA : 0)) >>> 0;
    return this.writeBlocks((at, part, crc) => P.blechPluginBegin(this.channel, (selector | at) >>> 0, part.length, crc, name, model), bytes, model, onProgress, signal, true);
  }

  /** Deletes KORG/blechtribe/Media/<name>.bmp (`blla`: .blla): PLUGIN BEGIN with FILE_MEDIA and length 0. A file that is not there is a card error. */
  async mediaFileDelete(name, blla, model) {
    const selector = (P.BLECH.FILE_MEDIA | (blla ? P.BLECH.FILE_BLLA : 0)) >>> 0;
    await this.blechAttempts("write", async () => P.parseBlechFileBegin(await this.blechExchange(P.blechPluginBegin(this.channel, selector, 0, 0, name, model), "blech-file-begin"), this.channel, model));
  }

  /** The entries of KORG/blechtribe/System (`folder` LIST_MEDIA: Media), `{ name, size, folder }` in folder order; empty when there is no such folder. */
  async folderList(model, max = 256, folder = 0) {
    const rows = [];
    for (let i = 0; i < max; i++) {
      let row;
      try {
        row = await this.blechAttempts("read", async () => P.parseBlechFolderList(await this.blechExchange(P.blechFolderList(this.channel, i, model, folder), "blech-folder-list"), this.channel, model));
      } catch (e) {
        if (i === 0 && e instanceof SendError && e.status === P.BLECH.STATUS.FILE && (e.code === FR_NO_FILE || e.code === FR_NO_PATH)) return rows;
        throw e;
      }
      if (!row) break;
      rows.push(row);
    }
    return rows;
  }

  /** One CARD request and its answer; `values` as blechCard takes them. A wrong CRC in the answer asks once more, nothing else is repeated. */
  async card(op, path, values, model) {
    const what = op === P.BLECH.CARD_OP.LIST || op === P.BLECH.CARD_OP.SPACE ? "read" : "write";
    return this.blechAttempts(what, async () =>
      P.parseBlechCard(await this.exchange({ msg: P.blechCard(this.channel, op, path, { ...values, model }), expect: { kind: "blech-card", timeout: CARD_MS } }), this.channel, model));
  }

  /** The file at `path` (its bytes, from the card's root), whole. Its size is asked first. */
  async cardRead(path, model, onProgress, signal) {
    const file = cardFile(path);
    const { size } = await this.blechAttempts("read", async () => file.parse(await this.blechExchange(file.one(this.channel, 0, 0, model), file.kind), this.channel, 0, model));
    if (size > P.BLECH.SAMPLE_LIMIT) throw new SendError("protected", text("card.tooLarge"));
    onProgress?.(0, size);
    return this.transferRead(size, model, () => this.readBlocks(at => at, 0, size, model, onProgress, false, { file, signal }));
  }

  /** The bytes into the upload file, `name` on the device's display. It has no other name until CARD's COMMIT gives it one. */
  async cardUpload(bytes, name, model, onProgress, signal) {
    const begin = (at, part, crc) => P.blechCard(this.channel, P.BLECH.CARD_OP.BEGIN, name, { a: at, b: part.length, c: crc, model });
    if (!bytes.length) {
      await this.blechAttempts("write", async () => P.parseBlechCardBegin(await this.blechExchange(begin(0, bytes, 0), "blech-file-begin"), this.channel, model));
      return;
    }
    await this.writeBlocks(begin, bytes, model, onProgress, signal, true);
  }

  /** Asks for place `slot` of the `kind` ("ifx" or "mfx") effect menu (FX SLOT); the firmware grows the menu to it. `{ kind, slot, count }`, count the menu's length now. */
  async fxSlot(kind, slot, model) {
    return this.blechAttempts("write", async () => P.parseBlechFxSlot(await this.blechExchange(P.blechFxSlot(this.channel, kind, slot, model), "blech-fx-slot"), this.channel, model));
  }

  /** The size of e2sFx.all on the card (FILE_FX); 0 when there is none, null when the firmware answers out of range (it is from before the read). */
  async fxFileSize(model) {
    try {
      return (await this.blechAttempts("read", async () => P.parseBlechFileRead(await this.blechExchange(P.blechFileRead(this.channel, P.BLECH.FILE_FX, 0, model), "blech-file-read"), this.channel, 0, model))).size;
    } catch (e) {
      if (e instanceof SendError && e.status === P.BLECH.STATUS.FILE) return 0;
      if (e instanceof SendError && e.status === P.BLECH.STATUS.RANGE) return null;
      throw e;
    }
  }

  /**
   * The bytes as the new e2sFx.all (needs FLAG_FX_WRITE): the first block makes the file anew (and KORG/blechtribe/Presets when it is
   * missing), every block is read back from the card with its CRC. The loader reads it at the next power-on.
   */
  async fxFileWrite(bytes, model, onProgress) {
    return this.writeBlocks((at, part, crc) => P.blechFileBegin(this.channel, (P.BLECH.FILE_FX | at) >>> 0, part.length, crc, model), bytes, model, onProgress);
  }

  /** `length` bytes of e2sFx.all from `at`, in blocks of the device's largest size, each checked against its CRC. */
  async fxFileRead(at, length, model) {
    return this.readBlocks(offset => (P.BLECH.FILE_FX | offset) >>> 0, at, length, model);
  }

  /** The whole e2sFx.all of `size` bytes. */
  async fxFileReadWhole(size, model) {
    return this.transferRead(size, model, () => this.fxFileRead(0, size, model));
  }

  /** A FILE offset of the sample file (`temp`: its temp file) at `at`. */
  sampleSelector(temp, at = 0) {
    return (P.BLECH.FILE_SAMPLE | (temp ? P.BLECH.FILE_OTHER : 0) | at) >>> 0;
  }

  /**
   * The size of the sample file (`temp`: its temp file); 0 when there is none, which the firmware tells by FatFs FR_NO_FILE (4) or
   * FR_NO_PATH (5). Any other card error is thrown: taken for an empty card, an add would write a new header over the real file.
   */
  async sampleFileSize(model, temp = false) {
    try {
      return (await this.blechAttempts("read", async () => P.parseBlechFileRead(await this.blechExchange(P.blechFileRead(this.channel, this.sampleSelector(temp), 0, model), "blech-file-read"), this.channel, 0, model))).size;
    } catch (e) {
      if (e instanceof SendError && e.status === P.BLECH.STATUS.FILE && (e.code === FR_NO_FILE || e.code === FR_NO_PATH)) return 0;
      throw e;
    }
  }

  /** `length` bytes of the sample file from `at`, in blocks of the device's largest size, each checked against its CRC; fewer come back at the end of the file. */
  async sampleFileRead(at, length, model, onProgress, temp = false) {
    return this.readBlocks(offset => this.sampleSelector(temp, offset), at, length, model, onProgress, true);
  }

  /**
   * `bytes` into the sample file from `at` (the file is made when it is not there and never cut: a block at 0 rewrites the header
   * in place), in blocks of the largest size, each read back from the card with its CRC. In the temp file a block at 0 makes it anew.
   */
  async sampleFileWrite(at, bytes, model, onProgress, temp = false) {
    return this.writeBlocks((done, part, crc) => P.blechFileBegin(this.channel, this.sampleSelector(temp, at + done), part.length, crc, model), bytes, model, onProgress);
  }

  /** `length` bytes (at most COPY_MAX) from one sample file to the other, on the card; the CRC-32 of the bytes copied comes back. */
  async sampleFileCopy(from, to, length, model) {
    const r = await this.blechAttempts("write", async () =>
      P.parseBlechFileCopy(await this.blechExchange(P.blechFileCopy(this.channel, this.sampleSelector(from.temp, from.at), this.sampleSelector(to.temp, to.at), length, model), "blech-file-copy", length / 4), this.channel, model));
    if (r.copied !== length) throw new SendError("reply", text("sender.fileCopy", { got: r.copied, want: length }));
    return r.crc;
  }

  /** Deletes the sample file (`temp`: its temp file). */
  async sampleFileDelete(model, temp = false) {
    await this.blechAttempts("write", async () => P.parseBlechFileDelete(await this.blechExchange(P.blechFileDelete(this.channel, this.sampleSelector(temp), model), "blech-file-delete"), this.channel, model));
  }

  /** The CRC-32 of `length` bytes (at most COPY_MAX) of a sample file, read from the card by the device and not sent. */
  async sampleFileCrc(at, length, model, temp = false) {
    const r = await this.blechAttempts("read", async () =>
      P.parseBlechFileCrc(await this.blechExchange(P.blechFileCrc(this.channel, this.sampleSelector(temp, at), length, model), "blech-file-crc", length / 4), this.channel, model));
    if (r.length !== length) throw new SendError("reply", text("sender.fileCheck", { got: r.length, want: length }));
    return r.crc;
  }

  /**
   * Run the steps. Stops at the first failure and says where. `check(step, value, i)` may return a
   * reason to stop after a step that answered.
   * @returns {Promise<{ok: true, results: object[]} | {ok: false, results: object[], failedAt: number, error: SendError}>}
   */
  async run(steps, { onStep, check } = {}) {
    // The last line of the rule in data/protected.mjs: nothing of a run goes out when one step would touch a protected region.
    const refused = refuseSteps(steps, { build: this.build });
    if (refused) return { ok: false, results: [], failedAt: refused.step, error: new SendError("protected", refused.message, { region: refused.region.id }) };
    const results = [];
    for (let i = 0; i < steps.length; i++) {
      const step = steps[i];
      let value;
      try {
        const sent = this.blech ? P.describeMessage(step.msg) : null;
        if (sent?.kind === "write-address") {
          // A Hacktribe write is two steps, address and data; BLECH sends them as one block with its CRC.
          const next = steps[i + 1];
          const data = next && P.describeMessage(next.msg);
          if (data?.kind !== "write-data") throw new SendError("reply", text("sender.addressOnly"));
          const bytes = Uint8Array.from(syxDec(next.msg.slice(7, -1))).subarray(0, sent.length);
          value = await this.blechWrite(sent.addr, bytes);
          results.push({ step, value }, { step: next, value });
          onStep?.(i + 2, steps.length);
          i++;
          continue;
        }
        const blech = this.blech && this.blechStep(sent);
        value = blech ? await blech : this.decode(step, await this.exchange(step));
        checkReadGuard(step, value);
      } catch (e) {
        const error = e instanceof SendError ? e : new SendError(step.guard ? "unexpected-code" : "reply", textOf(e));
        return { ok: false, results, failedAt: i, error };
      }
      if ((step.role === "verify" || step.role === "guard") && step.compare) {
        const ignore = new Set(step.ignore || []);
        const bad = [];
        for (let k = 0; k < step.compare.length; k++) if (!ignore.has(k) && value[k] !== step.compare[k]) bad.push(k);
        if (bad.length) {
          const what = step.role === "guard"
            ? text("sender.guardMismatch", { addr: step.target.addr.toString(16), count: bad.length })
            : text("sender.verifyMismatch", { count: bad.length, first: bad[0] });
          return { ok: false, results, failedAt: i, error: new SendError("mismatch", what, { bad, got: value }) };
        }
      }
      // A caller that knows what answer to expect (a replay) can stop the run here.
      const unexpected = check?.(step, value, i);
      if (unexpected) return { ok: false, results, failedAt: i, error: new SendError("replay-mismatch", unexpected) };
      results.push({ step, value });
      onStep?.(i + 1, steps.length);
    }
    return { ok: true, results };
  }
}

/** The backups a run collected, ready for plan({ kind: "restore" }). */
export const backupsOf = results => results
  .filter(r => r.step.role === "backup" && r.step.target)
  .map(r => ({ addr: r.step.target.addr, bytes: Uint8Array.from(r.value) }));
