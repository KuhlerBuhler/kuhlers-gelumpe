/**
 * A stand-in for the hardware.
 *
 * It answers the extended SysEx commands Hacktribe adds, out of a real
 * firmware image, so the addresses are the ones the device would use.
 *
 * What makes it worth having is not that it answers, but that it refuses.
 * The hardware has exactly one way of saying no, which is to say nothing at
 * all, and a silent device looks the same whether the address was wrong, the
 * length was wrong, or the global channel did not match. Here every refusal
 * comes with a reason.
 */
import { syxEnc, syxDec, u32le, readU32le } from "./bytes.mjs";
import { ramToFile, fileToRam, RAM_BASE } from "./layout.mjs";
import { BLOCKS } from "./map/index.mjs";
import EXEC from "../data/exec.mjs";
import { BLECH, crc32, pluginName } from "./protocol.mjs";
import { refusal, RAM_WINDOW } from "./protect.mjs";
import { allowedRegions } from "./plan.mjs";
import { protectTable } from "./sysex-table.mjs";
import { menuLength, presetRoom, setMenuLength } from "./presets.mjs";

/** Where the emulator's firmware kept the LED table (measure:2026-10-14/led-zustand-ram); the stand-in starts with all LEDs dark. */
const LED = BLOCKS.get("ledState");
const LED_TABLE = 0xc06c2b14;
/** The queue of the panel's messages (measure:2026-10-29/test-modus-fernsteuerung); the stand-in starts with an empty one. */
const PANEL_QUEUE = BLOCKS.get("panelQueue");
const PANEL_RING = 0xc06ac168;

/** The three sample tables sit behind the image; each is plain memory of count * stride bytes. */
const SAMPLE_TABLES = ["sampleName", "samplePlayback", "sampleMeta"].map(name => BLOCKS.get(name).meta.table);

/** RAM outside the image that the map declares (the display buffer, the LED table, the sample tables) or the editor uses (the stub buffer), modelled as plain memory. */
const WORK_RAM = [
  ...[BLOCKS.get("display")].flatMap(b => [b.meta.ram, b.meta.sent].map(start => ({ start, size: b.size }))),
  ...SAMPLE_TABLES.map(t => ({ start: t.ram, size: t.count * t.stride })),
  { start: EXEC.stubAt, size: EXEC.stubSize },
  { start: LED.meta.pointer.at, size: 4 },
  { start: LED.meta.synth.pointer.at, size: 4 },
  { start: LED_TABLE, size: LED.size },
  { start: PANEL_QUEUE.meta.ram, size: PANEL_QUEUE.size },
  { start: PANEL_RING, size: PANEL_QUEUE.meta.entry * PANEL_QUEUE.meta.entries },
];

export const CMD = {
  SEARCH: 0x50,
  PATTERN_REQUEST: 0x10,
  PATTERN_DUMP: 0x40,
  STORED_PATTERN_REQUEST: 0x1c,
  GLOBAL_REQUEST: 0x0e,
  GLOBAL_DUMP: 0x51,
  READ_RAM: 0x52,
  WRITE_ADDR: 0x53,
  WRITE_DATA: 0x54,
  READ_FLASH: 0x55,
  EXECUTE: 0x57,
};

/** Hacktribe's reply to a RAM or flash read carries 0x54 (measure:2026-09-14/sysex-channel). */
const READ_REPLY = 0x54;

/** Reading at or above this address hangs the real device. */
export const HANG_ABOVE = 0x1000000;

const PATTERN_SIZE = 0x4000;
const GLOBAL_SIZE = 256;
const ascii = (bytes, at, n) => String.fromCharCode(...bytes.slice(at, at + n));
/** Part byte 37, glide, is dropped by a pattern dump (measure:2026-09-22/pattern-write-glide). */
const GLIDE = { at: 0x800 + 37, stride: 0x330, parts: 16 };

/** An empty but well-formed pattern buffer, for a device nobody gave one. */
function blankPattern() {
  const b = new Uint8Array(PATTERN_SIZE);
  [..."PTST"].forEach((c, i) => { b[i] = c.charCodeAt(0); });
  [..."PTED"].forEach((c, i) => { b[15356 + i] = c.charCodeAt(0); });
  return b;
}

function blankGlobal(channel) {
  const b = new Uint8Array(GLOBAL_SIZE);
  [..."GLST"].forEach((c, i) => { b[i] = c.charCodeAt(0); });
  b[41] = channel;
  return b;
}

/** The names the sample file and its temp file have in the card map of the simulation. */
export const SAMPLE_FILE = "e2sSample.all";
export const SAMPLE_TEMP = "e2sSample.tmp";
/** Which sample file a FILE offset names: bit 30 for the sample file, bits 30 and 31 for the temp file; null for the update folder's files. */
const sampleFileName = offset => (offset & BLECH.FILE_SAMPLE ? (offset & BLECH.FILE_OTHER ? SAMPLE_TEMP : SAMPLE_FILE) : null);
/** The name the effect collection has in the card map of the simulation (KORG/blechtribe/Presets/ on the card). */
export const FX_FILE = "e2sFx.all";

export class SimDevice {
  /**
   * @param {object} opts
   * @param {import("./image.mjs").VsbImage} opts.image the firmware to serve
   * @param {number} [opts.channel] global channel; the default is deliberately
   *   not zero, because Hacktribe's own scripts assume zero and this is the
   *   trap most worth reproducing
   * @param {(addr: number) => boolean|void} [opts.execute] stands in for running
   *   code, for tests: called with the address, a result of false stays silent.
   *   Without it an execute is a fault, as in the twin the gate dry-runs on.
   * @param {boolean} [opts.hacktribe] answers Hacktribe's commands 0x52 to 0x57; off, the device is Korg's original
   * @param {boolean|number} [opts.blech] answers BLECH's own commands (docs/messungen/2026-10-15-blech-sysex.md); a number is the largest block
   * @param {Map<string, Uint8Array>} [opts.card] the update folder of the card ("SYSTEM.VSB", "ORIGINAL.BIN"): BLECH's FILE commands work on it
   * @param {boolean} [opts.fxRead] the firmware knows bit 29 of a FILE offset (FLAG_FX_READ, e2sFx.all); off, it is a BLECHTRIBE from before it
   * @param {boolean} [opts.fxWrite] FILE BEGIN takes e2sFx.all (FLAG_FX_WRITE); off, it is a BLECHTRIBE that only reads it
   * @param {boolean} [opts.pipeline] FILE READ STREAM and requests sent ahead (FLAG_PIPELINE); off, it is a BLECHTRIBE from before them
   * @param {boolean} [opts.bootFiles] the firmware files of the boot menu (FLAG_BOOT_FILES): PLUGIN BEGIN with bit 31 writes "<name>.VSB" of the card map, FOLDER LIST lists the folder; off, a BLECHTRIBE from before them
   * @param {boolean} [opts.mediaFiles] start images and loading animations (FLAG_MEDIA_FILES): PLUGIN BEGIN with bit 30 writes "Media/<name>.bmp" (bit 29: .blla) of the card map, FOLDER LIST with LIST_MEDIA lists them; off, a BLECHTRIBE from before them
   * @param {boolean} [opts.fxSlot] FX SLOT grows the effect menus of the image on request (FLAG_FX_SLOT); off, a BLECHTRIBE from before it
   * @param {boolean} [opts.transfer] TRANSFER takes the total of a file write for the display (FLAG_TRANSFER), kept in `transfers`; off, a BLECHTRIBE from before it
   * @param {boolean} [opts.transferRead] TRANSFER also announces a file read (FLAG_TRANSFER_READ); off, a BLECHTRIBE from before it
   * @param {boolean} [opts.stub] WRITE and EXEC reach the stub buffer (FLAG_STUB); off on the blue Electribe 2, a BLECHTRIBE from before it, whose table refuses the stub buffer
   * @param {import("./card-sim.mjs").SimCard} [opts.cardFiles] the whole card for CARD (FLAG_CARD); without it, a BLECHTRIBE from before the command
   * @param {number} [opts.model] the model byte of its frames: 0x24 the Sampler, 0x23 Korg's firmware of the blue Electribe 2 (with BLECH its table opens the effect records alone)
   */
  constructor({ transfer = true, transferRead = transfer, image = null, channel = 9, flash = null, pattern = null, global = null, version = [2, 2], execute = null, hacktribe = true, blech = false, card = null, fxRead = true, fxWrite = true, pipeline = true, bootFiles = true, mediaFiles = true, fxSlot = true, stub = true, cardFiles = null, model = 0x24 } = {}) {
    this.cardFiles = cardFiles;
    this.model = model;
    this.stub = stub || model !== 0x23;
    this.fxSlot = fxSlot;
    this.transfer = transfer;
    this.transferRead = transferRead;
    this.transfers = [];
    this.bootFiles = bootFiles && model !== 0x23;
    this.mediaFiles = mediaFiles;
    this.pipeline = pipeline;
    /** The answers after the first one of a request that has several (FILE READ STREAM); a transport takes them with takeFollowUp() after handle(). */
    this.followUp = [];
    this.card = card;
    this.fxRead = fxRead;
    this.fxWrite = fxRead && fxWrite;
    this.execute = execute;
    this.hacktribe = hacktribe;
    this.blech = blech ? { maxBlock: blech === true ? 0x8000 : blech, build: model === 0x23 ? "synth" : hacktribe ? "hacktribe" : "stock" } : null;
    this.blechPending = null;
    this.image = image;
    this.version = version;
    this.flash = flash;
    this.channel = channel;
    this.faults = [];
    this.pendingWrite = null;
    this.work = WORK_RAM.map(w => ({ ...w, bytes: new Uint8Array(w.size) }));
    const { ram: drawn, sent } = BLOCKS.get("display").meta;       // the stand-in shows at once what is drawn
    this.work.find(w => w.start === sent).bytes = this.work.find(w => w.start === drawn).bytes;
    // The blue Electribe 2 reaches the same LED table through its own pointer (data/map/screen.mjs).
    const ledPointer = model === 0x23 ? LED.meta.synth.pointer.at : LED.meta.pointer.at;
    this.work.find(w => w.start === ledPointer).bytes.set(u32le(LED_TABLE - LED.meta.offset));
    const leds = this.work.find(w => w.start === LED_TABLE).bytes;
    for (let i = 0; i < LED.meta.count; i++) leds[i * LED.meta.stride] = i;
    const queue = this.work.find(w => w.start === PANEL_QUEUE.meta.ram).bytes;
    queue.set(u32le(PANEL_RING), 0x04);
    queue[0x0c] = PANEL_QUEUE.meta.entry;
    queue.set(u32le(PANEL_QUEUE.meta.entry * PANEL_QUEUE.meta.entries - 1).slice(0, 2), 0x18);
    this.pattern = pattern ? Uint8Array.from(pattern) : blankPattern();
    /** The stored patterns by their number from 0; the others are blank. */
    this.bank = new Map();
    /** The sequencer runs: neither the current nor a stored pattern is sent. */
    this.playing = false;
    this.global = global ? Uint8Array.from(global) : blankGlobal(channel);
  }

  /** A message of the panel (type and four data bytes), as turning a control puts it into the firmware's queue. */
  panelMessage(message) {
    const { ram, entry, entries } = PANEL_QUEUE.meta;
    const queue = this.work.find(w => w.start === ram).bytes;
    const at = queue[0x10] | (queue[0x11] << 8);
    this.work.find(w => w.start === PANEL_RING).bytes.set(Uint8Array.from({ length: entry }, (_, i) => message[i] ?? 0), at);
    queue.set(u32le((at + entry) % (entry * entries)).slice(0, 2), 0x10);
  }

  get head() { return [0x42, 0x30 + this.channel, 0x00, 0x01, this.model]; }

  get ram() { return this.image?.bytes ?? null; }

  fault(code, message) {
    const entry = { code, message };
    this.faults.push(entry);
    return entry;
  }

  /** True while the device would still be answering at all. */
  get hung() { return this.faults.some(f => f.code === "hang"); }

  /**
   * Take one SysEx message and give back what the device would send, or null
   * for the silence that stands for every kind of no.
   */
  handle(message) {
    this.followUp = [];
    const data = Array.from(message);
    if (this.hung) return null;
    if (data[0] !== 0xf0 || data[data.length - 1] !== 0xf7) {
      this.fault("framing", "not a SysEx message: it must start with F0 and end with F7");
      return null;
    }
    const body = data.slice(1, -1);

    if (body[0] === 0x42 && body[1] === CMD.SEARCH) {
      // 15 bytes as measured; bytes 7 to 9 are not recorded and stay as they were.
      return [0xf0, 0x42, 0x50, 0x01, this.channel, 0x00, this.model, 0x01, 0x00, 0x00, this.version[0], this.version[1], 0x00, 0x00, 0xf7];
    }

    if (body.length < 6) {
      this.fault("truncated", "the message is too short to hold a command");
      return null;
    }

    const channel = body[1] - 0x30;
    if (body[0] !== 0x42 || channel !== this.channel) {
      this.fault("channel",
        `addressed to global channel ${channel}, this device is on ${this.channel}. ` +
        `The real device answers nothing, which looks exactly like an unimplemented command.`);
      return null;
    }

    // Korg's blue firmware takes a frame of its own model only, as BLECH's commands there do (tools/patch/blech_sysex.py MODEL).
    if (this.model === 0x23 && body[4] !== 0x23) return null;
    const cmd = body[5];
    const payload = syxDec(body.slice(6));

    if ((cmd >= BLECH.INFO && cmd <= BLECH.FLASH) || cmd === BLECH.EXEC || (this.fxSlot && cmd === BLECH.FX_SLOT) || (this.cardFiles && cmd === BLECH.CARD) || (this.transfer && cmd === BLECH.TRANSFER) || (this.card && (cmd === BLECH.FILE_READ || cmd === BLECH.FILE_BEGIN || cmd === BLECH.FILE_COPY || cmd === BLECH.FILE_DELETE || cmd === BLECH.FILE_CRC || (this.pipeline && cmd === BLECH.FILE_READ_STREAM) || ((this.bootFiles || this.mediaFiles) && (cmd === BLECH.PLUGIN_BEGIN || cmd === BLECH.FOLDER_LIST))))) return this.blech ? this.blechCommand(cmd, body.slice(6)) : null;
    // The firmware with BLECH drops Hacktribe's commands (tools/patch/blech_sysex.py); only EXIT at power-on lets them through.
    if (this.blech && cmd >= CMD.READ_RAM && cmd <= CMD.EXECUTE) return null;
    if (!this.hacktribe && cmd >= CMD.READ_RAM && cmd <= 0x58) return this.unknown(cmd);

    if ([CMD.READ_RAM, CMD.WRITE_ADDR, CMD.WRITE_DATA].includes(cmd) && !this.image) {
      this.fault("no-image",
        "the simulation was started without a firmware image, so it answers patterns and globals and " +
        "refuses everything that reads or writes RAM. Load a SYSTEM.VSB to try RAM edits.");
      return null;
    }

    switch (cmd) {
      case CMD.STORED_PATTERN_REQUEST: {
        const n = body[6] | (body[7] << 7);
        return this.playing || !(n < 250) ? null : [0xf0, ...this.head, 0x4c, body[6], body[7], ...syxEnc(this.bank.get(n) ?? blankPattern()), 0xf7];
      }
      case CMD.PATTERN_REQUEST: return this.playing ? null : [0xf0, ...this.head, CMD.PATTERN_DUMP, ...syxEnc(this.pattern), 0xf7];
      case CMD.PATTERN_DUMP: return this.loadPattern(payload);
      case CMD.GLOBAL_REQUEST: return [0xf0, ...this.head, CMD.GLOBAL_DUMP, ...syxEnc(this.global), 0xf7];
      case CMD.GLOBAL_DUMP: return this.loadGlobal(payload);
      case CMD.READ_RAM: return this.readRam(payload);
      case CMD.WRITE_ADDR: return this.writeAddr(payload);
      case CMD.WRITE_DATA: return this.writeData(body.slice(6));
      case CMD.READ_FLASH: return this.readFlash(payload);
      case CMD.EXECUTE:
        // Only a test that brings its own stand-in for running code gets an answer; the twin never does.
        if (this.execute) return this.execute(readU32le(payload, 0)) === false ? null : [0xf0, ...this.head, 0x21, 0xf7];
        this.fault("execute",
          "this command runs code at an address on the device. Nothing here simulates that, and " +
          "on hardware a wrong address is not a failed read, it is whatever the processor does next.");
        return null;
      default:
        return this.unknown(cmd);
    }
  }

  unknown(cmd) {
    this.fault("unknown-command", `command ${cmd.toString(16)} is not one this device knows`);
    return null;
  }

  /** What BLECH's firmware says about a range: the rule of src/protect.mjs, with 3 for out of range and 2 for refused. */
  blechStatus(op, addr, length) {
    // The firmware tests the window first, so the loader and the DSP ports, which lie outside it, are out of range rather than refused.
    if (length < 1 || length > this.blech.maxBlock || addr < RAM_WINDOW.start || addr + length > RAM_WINDOW.end) return BLECH.STATUS.RANGE;
    // A blue BLECHTRIBE from before FLAG_STUB: its table opened the effect records alone.
    const declared = this.stub ? undefined : allowedRegions({ build: this.blech.build }).filter(r => r.what !== "stub buffer");
    return refusal({ space: "ram", op, addr, length }, { build: this.blech.build, declared }) ? BLECH.STATUS.REFUSED : BLECH.STATUS.OK;
  }

  blechReply(func, ...values) {
    return [0xf0, ...this.head, func, ...syxEnc(values.flatMap(u32le)), 0xf7];
  }

  /**
   * BLECH's four commands (INFO, READ, WRITE BEGIN, WRITE DATA). Like the firmware: a write is declared first and its range
   * checked then, the bytes are checked against their CRC before anything is copied, and the answer to DATA carries the CRC of
   * what is in RAM afterwards. A DATA message without a declaration, or a short one, is not answered.
   */
  blechCommand(cmd, encoded) {
    const payload = syxDec(encoded);
    const word = i => readU32le(payload, i * 4);
    if (cmd === BLECH.INFO) {
      const flags = 7 | BLECH.FLAG_EXEC | (this.flash ? BLECH.FLAG_FLASH : 0) | (this.card ? BLECH.FLAG_FILE | BLECH.FLAG_SAMPLE | (this.fxRead ? BLECH.FLAG_FX_READ : 0) | (this.fxWrite ? BLECH.FLAG_FX_WRITE : 0) : 0) | (this.pipeline ? BLECH.FLAG_PIPELINE : 0) | (this.card && this.bootFiles ? BLECH.FLAG_BOOT_FILES : 0) | (this.card && this.mediaFiles ? BLECH.FLAG_MEDIA_FILES : 0) | (this.fxSlot ? BLECH.FLAG_FX_SLOT : 0) | (this.transfer ? BLECH.FLAG_TRANSFER : 0) | (this.transferRead ? BLECH.FLAG_TRANSFER_READ : 0) | (this.stub ? BLECH.FLAG_STUB : 0) | (this.cardFiles ? BLECH.FLAG_CARD : 0);
      return this.blechReply(BLECH.R_INFO, 0, BLECH.VERSION, flags, this.blech.maxBlock, protectTable({ build: this.blech.build }).crc, BLECH.FLASH_MAX);
    }
    if (cmd === BLECH.CARD) {
      const { replies, upload } = this.cardFiles.handle(payload, this.blech.maxBlock);
      if (upload !== undefined) this.blechPending = upload && { card: upload };
      const [first, ...rest] = replies.map(([func, words, bytes]) => [0xf0, ...this.head, func, ...syxEnc([...words.flatMap(u32le), ...bytes]), 0xf7]);
      this.followUp = rest;
      return first ?? null;
    }
    if (cmd === BLECH.DATA && this.blechPending?.card) {
      const upload = this.blechPending.card;
      this.blechPending = null;
      return this.blechReply(BLECH.R_DATA, ...this.cardFiles.data(upload, payload));
    }
    if (cmd === BLECH.FLASH) return this.blechFlash(payload);
    if (cmd === BLECH.EXEC) return this.blechExec(payload);
    if (cmd === BLECH.FILE_COPY || cmd === BLECH.FILE_DELETE || cmd === BLECH.FILE_CRC) return this.sampleCommand(cmd, payload);
    if (cmd === BLECH.FILE_READ_STREAM) return this.fileStream(payload);
    if (cmd === BLECH.PLUGIN_BEGIN || cmd === BLECH.FOLDER_LIST) return this.bootCommand(cmd, payload);
    if (cmd === BLECH.FX_SLOT) return this.fxSlotCommand(payload);
    if (cmd === BLECH.TRANSFER) {
      if (payload.length < 4) return null;
      this.transfers.push(word(0));
      return this.blechReply(BLECH.R_TRANSFER, 0, word(0));
    }
    if (cmd === BLECH.FILE_READ || cmd === BLECH.FILE_BEGIN || (cmd === BLECH.DATA && this.blechPending?.file)) return this.fileCommand(cmd, payload);
    if (!this.image) {
      this.fault("no-image", "the simulation was started without a firmware image, so BLECH's commands have no RAM to work on.");
      return null;
    }
    if (cmd === BLECH.READ) {
      if (payload.length < 8) return null;
      const addr = word(0);
      const length = word(1);
      let status = this.blechStatus("read", addr, length);
      let bytes = new Uint8Array(0);
      if (status === BLECH.STATUS.OK) {
        const at = this.locate(addr, length, "read");
        if (at.ok) bytes = at.buf.slice(at.offset, at.offset + length);
        else status = BLECH.STATUS.RANGE;
      }
      return [0xf0, ...this.head, BLECH.R_READ, ...syxEnc([...[status, addr, length, status === 0 ? crc32(bytes) : 0].flatMap(u32le), ...bytes]), 0xf7];
    }
    if (cmd === BLECH.BEGIN) {
      if (payload.length < 12) return null;
      this.blechPending = null;
      const [addr, length, crc] = [word(0), word(1), word(2)];
      const status = this.blechStatus("write", addr, length);
      if (status === BLECH.STATUS.OK) this.blechPending = { addr, length, crc };
      return this.blechReply(BLECH.R_BEGIN, status, addr, length);
    }
    const pending = this.blechPending;
    if (!pending) {
      this.fault("write-without-header", "BLECH data arrived with no BEGIN in front of it; the device does not answer it");
      return null;
    }
    this.blechPending = null;
    if (payload.length < pending.length) {
      this.fault("short-write", `BEGIN announced ${pending.length} bytes but only ${payload.length} arrived; the device answers with its own error`);
      return null;
    }
    const bytes = Uint8Array.from(payload.slice(0, pending.length));
    const { addr, length } = pending;
    if (crc32(bytes) !== pending.crc) return this.blechReply(BLECH.R_DATA, BLECH.STATUS.BAD_CRC, addr, length, crc32(bytes));
    const at = this.locate(addr, length, "write");
    if (!at.ok) return this.blechReply(BLECH.R_DATA, BLECH.STATUS.RANGE, addr, length, 0);
    at.buf.set(bytes, at.offset);
    return this.blechReply(BLECH.R_DATA, BLECH.STATUS.OK, addr, length, crc32(at.buf.subarray(at.offset, at.offset + length)));
  }

  /** FLASH READ as the firmware does it: 1 to FLASH_MAX bytes wholly below the end of the flash, else status 3. */
  blechFlash(payload) {
    if (payload.length < 8) return null;
    const [addr, length] = [readU32le(payload, 0), readU32le(payload, 4)];
    const fits = length >= 1 && length <= BLECH.FLASH_MAX && addr + length <= HANG_ABOVE;
    if (!fits) return this.blechReply(BLECH.R_FLASH, BLECH.STATUS.RANGE, addr, length, 0);
    if (!this.flash) {
      this.fault("no-flash-image", "no flash contents were given to the simulation, so the read is not answered. Pass { flash } to serve it.");
      return null;
    }
    const bytes = this.flash.slice(addr, addr + length);
    return [0xf0, ...this.head, BLECH.R_FLASH, ...syxEnc([...[0, addr, length, crc32(bytes)].flatMap(u32le), ...bytes]), 0xf7];
  }

  /**
   * EXEC as the firmware does it: only a word of the stub buffer the editor may write, else refused. Running it is the
   * `execute` stand-in's, as with Hacktribe's execute; it returns false for code that would not return 1.
   */
  blechExec(payload) {
    if (payload.length < 8) return null;
    const addr = readU32le(payload, 0);
    const inBuffer = addr % 4 === 0 && addr >= EXEC.stubAt && addr + 4 <= EXEC.stubAt + EXEC.stubSize;
    if (!inBuffer || this.blechStatus("write", addr, 4) !== BLECH.STATUS.OK) return this.blechReply(BLECH.R_EXEC, BLECH.STATUS.REFUSED, addr, 0);
    if (!this.execute) {
      this.fault("execute", "EXEC runs code at an address on the device. Nothing here simulates that.");
      return null;
    }
    return this.blechReply(BLECH.R_EXEC, BLECH.STATUS.OK, addr, this.execute(addr) === false ? 0 : 1);
  }

  /** The answers a request left behind (FILE READ STREAM sends one per block), once; a transport sends them after the one handle() returned. */
  takeFollowUp() {
    const rest = this.followUp;
    this.followUp = [];
    return rest;
  }

  /**
   * FILE READ STREAM (tools/patch/blech_sysex.py): up to STREAM_MAX blocks of `length` bytes from one request, each answered as FILE READ answers it. It
   * ends with the answer that says no or comes up short; a count outside 1 to STREAM_MAX gets one out-of-range answer.
   */
  fileStream(payload) {
    const [offset, length, count] = [0, 1, 2].map(i => readU32le(payload, i * 4));
    if (count < 1 || count > BLECH.STREAM_MAX) return this.blechReply(BLECH.R_FILE_READ, BLECH.STATUS.RANGE, offset, 0, 0, 0);
    const replies = [];
    for (let i = 0; i < count; i++) {
      const reply = this.fileCommand(BLECH.FILE_READ, [...u32le((offset + i * length) >>> 0), ...u32le(length)]);
      replies.push(reply);
      const words = syxDec(reply.slice(7, -1));
      if (readU32le(words, 0) !== BLECH.STATUS.OK || readU32le(words, 8) < length) break;
    }
    this.followUp = replies.slice(1);
    return replies[0];
  }

  /**
   * BLECH's FILE commands on the card's update folder, as the firmware does them (tools/patch/blech_sysex.py): bit 31 of the offset
   * chooses ORIGINAL.BIN, bit 30 the sample files, a first block at offset 0 makes the file anew, a read past
   * the end gives what is there.
   */
  fileCommand(cmd, payload) {
    const word = i => readU32le(payload, i * 4);
    // bits 30 and 29 name e2sFx.all (written only with FLAG_FX_WRITE); bit 29 any other way no file: the firmware makes the offset -1, which every range check refuses
    const bit29 = offset => this.fxRead && offset & BLECH.FILE_FX_BIT;
    const fx = offset => bit29(offset) && offset & BLECH.FILE_SAMPLE && !(offset & BLECH.FILE_OTHER);
    const name = offset => (fx(offset) ? FX_FILE : null) ?? sampleFileName(offset) ?? (offset & BLECH.FILE_OTHER ? "ORIGINAL.BIN" : "SYSTEM.VSB");
    const limit = offset => (fx(offset) && cmd === BLECH.FILE_READ ? BLECH.SAMPLE_LIMIT : fx(offset) && this.fxWrite ? BLECH.FX_LIMIT : bit29(offset) ? -1 : sampleFileName(offset) ? BLECH.SAMPLE_LIMIT : BLECH.FILE_LIMIT);
    const plain = offset => offset & ~(BLECH.FILE_OTHER | BLECH.FILE_SAMPLE | (this.fxRead ? BLECH.FILE_FX_BIT : 0));
    if (cmd === BLECH.FILE_READ) {
      const offset = plain(word(0)) >>> 0;
      const length = word(1);
      const file = this.card.get(name(word(0)));
      if (length > this.blech.maxBlock || offset + length > limit(word(0))) return this.blechReply(BLECH.R_FILE_READ, BLECH.STATUS.RANGE, offset, 0, 0, 0);
      // a card map may name a FatFs result per file in `errors` (a disk error, a card not ready) that a read gets instead of the file
      const fault = this.card.errors?.[name(word(0))];
      if (fault) return this.blechReply(BLECH.R_FILE_READ, BLECH.STATUS.FILE, offset, 0, fault, 0);
      // FatFs FR_NO_FILE in the CRC word, as the firmware sends it; `noCodes` on the card map: 0, as a firmware from before 1.4.6
      if (!file) return this.blechReply(BLECH.R_FILE_READ, BLECH.STATUS.FILE, offset, 0, this.card.noCodes ? 0 : 4, 0);
      const bytes = file.slice(Math.min(offset, file.length), Math.min(offset + length, file.length));
      return [0xf0, ...this.head, BLECH.R_FILE_READ, ...syxEnc([...[0, offset, bytes.length, crc32(bytes), file.length].flatMap(u32le), ...bytes]), 0xf7];
    }
    if (cmd === BLECH.FILE_BEGIN) {
      this.blechPending = null;
      const offset = plain(word(0)) >>> 0;
      const [length, crc] = [word(1), word(2)];
      const ok = length >= 1 && length <= this.blech.maxBlock && offset + length <= limit(word(0));
      if (ok) this.blechPending = { file: name(word(0)), addr: offset, length, crc };
      return this.blechReply(BLECH.R_FILE_BEGIN, ok ? BLECH.STATUS.OK : BLECH.STATUS.RANGE, offset, length);
    }
    const { file, addr, length, crc } = this.blechPending;
    this.blechPending = null;
    const bytes = Uint8Array.from(payload.slice(0, length));
    if (crc32(bytes) !== crc) return this.blechReply(BLECH.R_DATA, BLECH.STATUS.BAD_CRC, addr, length, crc32(bytes));
    // a first block at offset 0 makes the file anew, except the sample file itself: its header at 0 is rewritten in place
    const old = addr === 0 && file !== SAMPLE_FILE ? new Uint8Array(0) : this.card.get(file) ?? new Uint8Array(0);
    const next = new Uint8Array(Math.max(old.length, addr + length));
    next.set(old);
    next.set(bytes, addr);
    this.card.set(file, next);
    return this.blechReply(BLECH.R_DATA, BLECH.STATUS.OK, addr, length, crc32(next.subarray(addr, addr + length)));
  }

  /**
   * The firmware files of the boot menu (tools/patch/blech_sysex.py boot_code), as "<name>.VSB" of the card map beside SYSTEM.VSB: PLUGIN BEGIN
   * with bit 31 declares a write (a plugin name, never SYSTEM in any case, up to FILE_LIMIT), with length 0 it deletes the file; FOLDER LIST
   * answers the folder's entries (".", "..", then the files) one at a time. A plugin file without bit 31 is no part of this stand-in.
   */
  bootCommand(cmd, payload) {
    const word = i => readU32le(payload, i * 4);
    const S = BLECH.STATUS;
    if (cmd === BLECH.FOLDER_LIST) {
      const index = word(0);
      const media = this.mediaFiles && word(1) === BLECH.LIST_MEDIA;
      if (!media && !this.bootFiles) return null;
      const files = media
        ? [...this.card.keys()].filter(k => /^Media\/[^/]+$/i.test(k)).map(k => [k.slice(6), this.card.get(k).length, 0x20])
        : [...this.card.keys()].filter(k => /^(ORIGINAL\.BIN|[^/]+\.VSB)$/i.test(k)).map(k => [k, this.card.get(k).length, 0x20]);
      if (media && !files.length && ![...this.card.keys()].some(k => /^Media\//i.test(k))) {
        const out = new Uint8Array(16 + BLECH.LIST_NAME);
        out.set([S.FILE, index, 0, 5].flatMap(u32le));   // FR_NO_PATH: the card has no Media folder yet
        return [0xf0, ...this.head, BLECH.R_FOLDER_LIST, ...syxEnc([...out]), 0xf7];
      }
      const rows = [[".", 0, 0x10], ["..", 0, 0x10], ...files];
      const out = new Uint8Array(16 + BLECH.LIST_NAME);
      const row = rows[index];
      const status = index >= 0x10000 || !row ? S.RANGE : S.OK;
      out.set([status, index, row && !status ? row[1] : 0, row && !status ? row[2] : 0].flatMap(u32le));
      if (!status) out.set(Array.from(row[0].slice(0, BLECH.LIST_NAME - 1), c => c.charCodeAt(0)), 16);
      return [0xf0, ...this.head, BLECH.R_FOLDER_LIST, ...syxEnc([...out]), 0xf7];
    }
    this.blechPending = null;
    const [offset, length, crc] = [word(0), word(1), word(2)];
    const raw = payload.slice(12, 12 + BLECH.NAME_MAX);
    const end = raw.indexOf(0);
    const name = String.fromCharCode(...(end < 0 ? raw : raw.slice(0, end)));
    if (this.mediaFiles && offset & BLECH.FILE_MEDIA) return this.mediaBegin(offset, length, crc, name, raw);
    if (!this.bootFiles) return null;
    const plain = (offset & ~BLECH.FILE_OTHER) >>> 0;
    const ok = offset & BLECH.FILE_OTHER && pluginName(name) && raw.slice(name.length).every(b => b === 0) && name.toUpperCase() !== "SYSTEM" && plain + length <= BLECH.FILE_LIMIT;
    if (!ok) return this.blechReply(BLECH.R_FILE_BEGIN, S.RANGE, plain, length);
    const file = `${name}.VSB`;
    if (length === 0) {
      const had = [...this.card.keys()].find(k => k.toUpperCase() === file.toUpperCase());
      if (had) this.card.delete(had);
      return this.blechReply(BLECH.R_FILE_BEGIN, had ? S.OK : S.FILE, plain, 0);
    }
    if (length > this.blech.maxBlock) return this.blechReply(BLECH.R_FILE_BEGIN, S.RANGE, plain, length);
    this.blechPending = { file, addr: plain, length, crc };
    return this.blechReply(BLECH.R_FILE_BEGIN, S.OK, plain, length);
  }

  /**
   * PLUGIN BEGIN with bit 30 (tools/patch/blech_sysex.py media_name): "Media/<name>.bmp", with bit 29 ".blla", of the card map; a plugin name,
   * offset plus length up to MEDIA_LIMIT, never bit 31 as well. Length 0 deletes the file; on the blue Electribe 2, whose card code has no
   * delete, the file is left empty instead (a missing one is made empty), as the firmware does.
   */
  mediaBegin(offset, length, crc, name, raw) {
    const S = BLECH.STATUS;
    const plain = (offset & ~(BLECH.FILE_MEDIA | BLECH.FILE_BLLA)) >>> 0;
    if (!pluginName(name) || !raw.slice(name.length).every(b => b === 0)) return this.blechReply(BLECH.R_FILE_BEGIN, S.RANGE, offset, length);
    // a range or bit 31 the firmware refuses ends in boot_name, which answers 0x7FFFFFFF as the offset
    if (offset & BLECH.FILE_OTHER || plain + length > BLECH.MEDIA_LIMIT) return this.blechReply(BLECH.R_FILE_BEGIN, S.RANGE, 0x7fffffff, length);
    const file = `Media/${name}${offset & BLECH.FILE_BLLA ? ".blla" : ".bmp"}`;
    if (length === 0) {
      const had = [...this.card.keys()].find(k => k.toUpperCase() === file.toUpperCase());
      if (this.model === 0x23) {
        this.card.set(had ?? file, new Uint8Array(0));
        return this.blechReply(BLECH.R_FILE_BEGIN, S.OK, plain, 0);
      }
      if (had) this.card.delete(had);
      return this.blechReply(BLECH.R_FILE_BEGIN, had ? S.OK : S.FILE, plain, 0);
    }
    if (length > this.blech.maxBlock) return this.blechReply(BLECH.R_FILE_BEGIN, S.RANGE, plain, length);
    this.blechPending = { file, addr: plain, length, crc };
    return this.blechReply(BLECH.R_FILE_BEGIN, S.OK, plain, length);
  }

  /**
   * FX SLOT like tools/patch/fx_card.s fx_slot_request: kind 1 (inserts) or 2 (masters) and a place 1 to FX_SLOTS, else out of range; an
   * image without the preset tables of the BLECH patch is refused; otherwise its menu grows to the place, never shorter. The answer carries the length now.
   */
  fxSlotCommand(payload) {
    if (payload.length < 8) return null;
    const [kind, slot] = [readU32le(payload, 0), readU32le(payload, 4)];
    const name = { 1: "ifx", 2: "mfx" }[kind];
    const room = name && this.image ? presetRoom(this.image.bytes, name) : null;
    let status = BLECH.STATUS.OK;
    if (!name || slot < 1 || slot > BLECH.FX_SLOTS) status = BLECH.STATUS.RANGE;
    else if (!room?.agreed || !room.patched) status = BLECH.STATUS.REFUSED;
    else if (slot > room.count) setMenuLength(this.image.bytes, name, slot);
    const count = room ? menuLength(this.image.bytes, name).value : 0;
    return this.blechReply(BLECH.R_FX_SLOT, status, kind, slot, count);
  }

  /**
   * FILE COPY, FILE DELETE and FILE CRC on the sample file and its temp file (tools/patch/blech_sysex.py): COPY needs two different
   * sample files and 1 to COPY_MAX bytes, a source that ends early is refused before the target is made, the target is opened or made
   * and never cut; DELETE takes a sample file only and a missing file is a card error; CRC reads a range and sends no bytes.
   */
  sampleCommand(cmd, payload) {
    const word = i => readU32le(payload, i * 4);
    const file = sel => sampleFileName(sel);
    const offsetOf = sel => (sel & ~(BLECH.FILE_OTHER | BLECH.FILE_SAMPLE)) >>> 0;
    const S = BLECH.STATUS;
    if (cmd === BLECH.FILE_DELETE) {
      const name = file(word(0));
      if (!name) return this.blechReply(BLECH.R_FILE_DELETE, S.REFUSED, word(0));
      if (!this.card.has(name)) return this.blechReply(BLECH.R_FILE_DELETE, S.FILE, word(0));
      this.card.delete(name);
      return this.blechReply(BLECH.R_FILE_DELETE, S.OK, word(0));
    }
    if (cmd === BLECH.FILE_CRC) {
      const name = file(word(0));
      const [offset, length] = [offsetOf(word(0)), word(1)];
      if (!name) return this.blechReply(BLECH.R_FILE_CRC, S.REFUSED, offset, 0, 0);
      if (length < 1 || length > BLECH.COPY_MAX || offset + length > BLECH.SAMPLE_LIMIT) return this.blechReply(BLECH.R_FILE_CRC, S.RANGE, offset, 0, 0);
      const data = this.card.get(name);
      if (!data) return this.blechReply(BLECH.R_FILE_CRC, S.FILE, offset, 0, 0);
      if (offset + length > data.length) return this.blechReply(BLECH.R_FILE_CRC, S.RANGE, offset, 0, 0);
      return this.blechReply(BLECH.R_FILE_CRC, S.OK, offset, length, crc32(data.subarray(offset, offset + length)));
    }
    const [from, to, length] = [file(word(0)), file(word(1)), word(2)];
    if (!from || !to || from === to) return this.blechReply(BLECH.R_FILE_COPY, S.REFUSED, 0, 0);
    const [src, dst] = [offsetOf(word(0)), offsetOf(word(1))];
    if (length < 1 || length > BLECH.COPY_MAX || src + length > BLECH.SAMPLE_LIMIT || dst + length > BLECH.SAMPLE_LIMIT) return this.blechReply(BLECH.R_FILE_COPY, S.RANGE, 0, 0);
    const data = this.card.get(from);
    if (!data) return this.blechReply(BLECH.R_FILE_COPY, S.FILE, 0, 0);
    if (src + length > data.length) return this.blechReply(BLECH.R_FILE_COPY, S.RANGE, 0, 0);
    const bytes = data.slice(src, src + length);
    const old = this.card.get(to) ?? new Uint8Array(0);
    const next = new Uint8Array(Math.max(old.length, dst + length));
    next.set(old);
    next.set(bytes, dst);
    this.card.set(to, next);
    return this.blechReply(BLECH.R_FILE_COPY, S.OK, length, crc32(bytes));
  }

  /**
   * A whole pattern into the buffer. A dump of the wrong size or without its
   * frame is refused; on the device it would be silence or worse. Glide goes
   * missing the way it does on the hardware.
   */
  loadPattern(bytes) {
    if (bytes.length !== PATTERN_SIZE) {
      this.fault("pattern-length", `a pattern dump carries ${PATTERN_SIZE} bytes; this one carried ${bytes.length}`);
      return null;
    }
    if (ascii(bytes, 0, 4) !== "PTST" || ascii(bytes, 15356, 4) !== "PTED") {
      this.fault("pattern-frame", "the dump is not framed PTST ... PTED, so it is no pattern block");
      return null;
    }
    this.pattern = Uint8Array.from(bytes);
    for (let p = 0; p < GLIDE.parts; p++) this.pattern[GLIDE.at + p * GLIDE.stride] = 0;
    return [0xf0, ...this.head, 0x23, 0xf7];
  }

  loadGlobal(bytes) {
    if (bytes.length !== GLOBAL_SIZE) {
      this.fault("global-length", `a global dump carries ${GLOBAL_SIZE} bytes; this one carried ${bytes.length}`);
      return null;
    }
    if (ascii(bytes, 0, 4) !== "GLST") {
      this.fault("global-frame", "the dump does not start with GLST");
      return null;
    }
    this.global = Uint8Array.from(bytes);
    this.channel = this.global[41];
    return null;
  }

  /**
   * Turn a CPU address into an offset in the image.
   *
   * Note which address space this is. CPU RAM starts at 0xC0000000; the flash
   * commands take plain offsets, and it is a flash read past 0x1000000 that
   * hangs the hardware, not a high RAM address.
   *
   * @returns {{ok: true, offset: number}|{ok: false}}
   */
  locate(addr, length, what) {
    if (addr < RAM_BASE) {
      this.fault("not-ram",
        `${what} at 0x${addr.toString(16)} is not a CPU address. RAM starts at ` +
        `0x${RAM_BASE.toString(16)}; flash offsets go to the flash commands instead.`);
      return { ok: false };
    }
    const work = this.work.find(w => addr >= w.start && addr + length <= w.start + w.size);
    if (work) return { ok: true, buf: work.bytes, offset: addr - work.start };
    const offset = ramToFile(addr);
    if (offset < 0 || offset + length > this.ram.length) {
      this.fault("out-of-range",
        `${what} at 0x${addr.toString(16)} for ${length} bytes falls outside the image, which ` +
        `covers 0x${fileToRam(0).toString(16)} to 0x${fileToRam(this.ram.length).toString(16)}`);
      return { ok: false };
    }
    return { ok: true, buf: this.ram, offset };
  }

  readRam(payload) {
    if (payload.length < 8) {
      this.fault("truncated", "a read needs four bytes of address and four of length");
      return null;
    }
    const addr = readU32le(payload, 0);
    const length = readU32le(payload, 4);
    if (length === 0) { this.fault("zero-length", "a read of zero bytes"); return null; }

    const at = this.locate(addr, length, "read");
    if (!at.ok) return null;

    const slice = at.buf.subarray(at.offset, at.offset + length);
    return [0xf0, ...this.head, READ_REPLY, CMD.READ_RAM, 0x00, ...syxEnc(slice), 0xf7];
  }

  writeAddr(payload) {
    if (payload.length < 8) {
      this.fault("truncated", "a write header needs four bytes of address and four of length");
      return null;
    }
    const addr = readU32le(payload, 0);
    const length = readU32le(payload, 4);
    const at = this.locate(addr, length, "write");
    if (!at.ok) { this.pendingWrite = null; return null; }
    this.pendingWrite = { addr, length, offset: at.offset, buf: at.buf };
    return [0xf0, ...this.head, 0x21, 0xf7];
  }

  writeData(encoded) {
    if (!this.pendingWrite) {
      this.fault("write-without-header",
        "data arrived with no address in front of it; a write is two messages, 0x53 then 0x54");
      return null;
    }
    const { length, offset, buf } = this.pendingWrite;
    const bytes = syxDec(encoded);

    // The packing rounds up to whole blocks of seven, so a few trailing bytes
    // are expected. Anything short of the announced length is a real mistake,
    // and is precisely what the reference encoder produces when the length
    // leaves a remainder of six.
    if (bytes.length < length) {
      this.fault("short-write",
        `announced ${length} bytes but only ${bytes.length} arrived. If the length leaves a ` +
        `remainder of six when divided by seven, the encoder dropped the last block.`);
      this.pendingWrite = null;
      return null;
    }

    buf.set(Uint8Array.from(bytes.slice(0, length)), offset);
    this.pendingWrite = null;
    return [0xf0, ...this.head, 0x21, 0xf7];
  }

  /**
   * Flash lives in its own address space, with plain offsets rather than CPU
   * addresses, and this is where the dangerous edge is: a read at or above
   * 0x1000000 gets no answer, the display goes black and the device has to be
   * power cycled. Nothing is damaged, but the sweep that finds the edge costs
   * a restart every time, so this device goes unresponsive the same way
   * instead of politely declining.
   */
  readFlash(payload) {
    if (payload.length < 8) {
      this.fault("truncated", "a flash read needs four bytes of address and four of length");
      return null;
    }
    const addr = readU32le(payload, 0);
    if (addr >= HANG_ABOVE) {
      this.fault("hang",
        `flash read at 0x${addr.toString(16)}: at or above 0x${HANG_ABOVE.toString(16)} the ` +
        `device stops answering and the display goes black. Power cycle. Do not look for the ` +
        `edge by sweeping.`);
      return null;
    }
    if (!this.flash) {
      this.fault("no-flash-image",
        "no flash contents were given to the simulation, so the address is checked and the read " +
        "is not answered. Pass { flash } to serve it.");
      return null;
    }
    const length = readU32le(payload, 4);
    if (addr + length > this.flash.length) {
      this.fault("out-of-range", `flash read at 0x${addr.toString(16)} runs past the image`);
      return null;
    }
    return [0xf0, ...this.head, READ_REPLY, CMD.READ_FLASH, 0x00,
      ...syxEnc(this.flash.subarray(addr, addr + length)), 0xf7];
  }

  /** Convenience for tests: put bytes into RAM without a message. */
  poke(addr, bytes) {
    const at = this.locate(addr, bytes.length, "poke");
    if (at.ok) at.buf.set(bytes, at.offset);
    return at.ok;
  }

  /** Convenience for tests and scripts: read without building a message. */
  peek(addr, length) {
    const at = this.locate(addr, length, "peek");
    return at.ok ? Uint8Array.from(at.buf.subarray(at.offset, at.offset + length)) : null;
  }
}

export { u32le };
