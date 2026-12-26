/**
 * The SysEx messages the editor sends and the replies it accepts.
 *
 * Message bytes are built here and in the simulation, nowhere else in the
 * application: src/plan.mjs is the one caller that turns an edit into
 * messages, and test/plan.test.mjs checks that no other module builds them.
 *
 * Korg's commands (pattern and global dumps) and Hacktribe's extended ones
 * (RAM and flash) share one header, which carries the global channel. The
 * channel comes from the reply to the device search; assuming 0 makes every
 * command look unimplemented (measure:2026-09-14/sysex-channel).
 */
import { syxEnc, syxDec, u32le, readU32le } from "./bytes.mjs";
import { crc32 } from "./script/blob.mjs";
import { text, TextError } from "./text.mjs";

export const DEVICE_ID = 0x24;
export const FUNC = {
  PATTERN_REQUEST: 0x10,
  PATTERN_DUMP: 0x40,
  STORED_PATTERN_REQUEST: 0x1c,
  STORED_PATTERN_DUMP: 0x4c,
  GLOBAL_REQUEST: 0x0e,
  GLOBAL_DUMP: 0x51,
  READ_RAM: 0x52,
  WRITE_ADDR: 0x53,
  WRITE_DATA: 0x54,
  READ_FLASH: 0x55,
  EXECUTE: 0x57,
};
/**
 * Hacktribe answers a RAM or flash read with function 0x54 in byte 6, not
 * with the command's own number (measure:2026-09-14/sysex-channel).
 */
export const READ_REPLY = 0x54;
/** A RAM read answer carries the asked command and a zero in bytes 7 and 8 (measure:2026-10-08/geraeteprotokoll). */
export const READ_ECHO = [0x52, 0x00];
/** A flash read answer carries the asked command and a zero in bytes 7 and 8; seen in the emulator only (measure:2026-10-09/flash-dump). */
export const FLASH_ECHO = [0x55, 0x00];
/** A flash read at or past this offset gets no answer until the device is switched off (measure:2026-09-14/sysex-channel). */
export const FLASH_END = 0x1000000;
/** Both halves of a RAM write are acknowledged with function 0x21 (measure:2026-10-07/sample-name-ram). */
export const WRITE_ACK = 0x21;
/** A pattern dump is acknowledged with function 0x23 (measure:2026-10-08/geraeteprotokoll). */
export const PATTERN_ACK = 0x23;
export const PATTERN_SIZE = 0x4000;
export const GLOBAL_SIZE = 256;

/**
 * BLECH's own commands (tools/patch/blech_sysex.py, docs/messungen/2026-10-15-blech-sysex.md): RAM in blocks of up to
 * `maxBlock` bytes, each with a CRC-32 and an answer that carries a status. Every field of a payload is a 32-bit little
 * endian word, packed like every Electribe payload. They replace Hacktribe's 0x52 to 0x57, which the firmware with BLECH
 * drops unless EXIT was held at power-on, and work on Korg's original with BLECH too.
 */
export const BLECH = {
  INFO: 0x60, READ: 0x61, BEGIN: 0x62, DATA: 0x63, FLASH: 0x64, FILE_READ: 0x65, FILE_BEGIN: 0x66, PLUGIN_BEGIN: 0x67, EXEC: 0x6f,
  R_INFO: 0x68, R_READ: 0x69, R_BEGIN: 0x6a, R_DATA: 0x6b, R_FLASH: 0x6c, R_FILE_READ: 0x6d, R_FILE_BEGIN: 0x6e, R_EXEC: 0x70,
  FILE_COPY: 0x71, FILE_DELETE: 0x72, FILE_CRC: 0x73, FILE_READ_STREAM: 0x74, R_FILE_COPY: 0x79, R_FILE_DELETE: 0x7a, R_FILE_CRC: 0x7b,
  FOLDER_LIST: 0x75, R_FOLDER_LIST: 0x7d, FX_SLOT: 0x76, R_FX_SLOT: 0x7e, TRANSFER: 0x77, R_TRANSFER: 0x7f,
  /**
   * INFO flag: FX SLOT asks for a place of the insert (kind 1) or master effect menu (kind 2) up to FX_SLOTS. The firmware grows that menu
   * in RAM to the place, never shorter, and says ok or why not; a record is written there afterwards. The next power-on has the
   * firmware's length again (tools/patch/fx_card.s fx_slot_request).
   */
  FLAG_FX_SLOT: 0x4000,
  /** the last place FX SLOT grows a menu to, as far as the card loader goes (tools/patch/fx_card.s FX_SLOTS) */
  FX_SLOTS: 100,
  /**
   * INFO flag: the firmware files of the boot menu. PLUGIN BEGIN with FILE_OTHER in its offset writes KORG/blechtribe/System/<name>.VSB (never
   * SYSTEM: the device refuses that name in any case, and up to FILE_LIMIT), with length 0 it deletes the file; FOLDER LIST answers that folder's
   * entries one by one. Not on the blue Electribe 2, whose boot menu takes no file.
   */
  FLAG_BOOT_FILES: 0x2000,
  /**
   * INFO flag: start images and loading animations. PLUGIN BEGIN with FILE_MEDIA in its offset writes KORG/blechtribe/Media/<name>.bmp (with
   * FILE_BLLA as well <name>.blla), up to MEDIA_LIMIT, the folder made when it is missing; with length 0 it deletes the file (on the blue
   * Electribe 2, whose card code has no delete, it is left empty). FOLDER LIST with LIST_MEDIA lists that folder.
   */
  FLAG_MEDIA_FILES: 0x8000,
  /**
   * INFO flag: WRITE and EXEC reach the stub buffer of data/exec.mjs, the way of the keys from the computer (src/remote.mjs). Set on
   * every build; a BLECHTRIBE of the blue Electribe 2 from before it refuses both there, the red one always took them.
   */
  FLAG_STUB: 0x10000,
  /**
   * INFO flag: TRANSFER takes the number of bytes the coming file writes and copies put onto the card, so that the box on the device's
   * display (tools/patch/script_transfer.s) shows a percent; 0 takes the box away when the write ends early. Without it the box has the
   * file's name alone.
   */
  FLAG_TRANSFER: 0x20000,
  /** INFO flag: TRANSFER with TRANSFER_READ in the total announces a file read, which the display then shows like a write. */
  FLAG_TRANSFER_READ: 0x200000,
  TRANSFER_READ: 0x80000000,
  /**
   * INFO flag: CARD, one command for every folder and file of the card (tools/patch/card_files.py). A request is always CARD_REQUEST bytes:
   * the operation (CARD_OP), three words and the path from the card's root. A file is written through one upload file and gets its name in
   * the last step, so a transfer that ends early leaves nothing under it. 0x40000 is taken by the recordings of a later firmware.
   */
  FLAG_CARD: 0x80000,
  CARD: 0x78, R_CARD: 0x7c,
  CARD_OP: { LIST: 0, READ: 1, SPACE: 2, BEGIN: 3, COMMIT: 4, RENAME: 5, DELETE: 6, MKDIR: 7 },
  CARD_REQUEST: 512,
  /** bytes of a path, and of the new name behind it, with their closing zeros */
  CARD_TEXT: 496,
  /** the next entry in the answer of the last page of a folder */
  CARD_LIST_END: 0xffffffff,
  /** bit 30 of a PLUGIN BEGIN offset: a file in KORG/blechtribe/Media, <name>.bmp */
  FILE_MEDIA: 0x40000000,
  /** bit 29 as well: <name>.blla */
  FILE_BLLA: 0x20000000,
  /** offset plus length of a Media file: the largest loading animation the firmware reads (src/loading-anim.mjs MAX_BYTES) */
  MEDIA_LIMIT: 0x4000,
  /** the second word of FOLDER LIST: 0 lists KORG/blechtribe/System, this lists KORG/blechtribe/Media */
  LIST_MEDIA: 1,
  /** bytes of the name in a FOLDER LIST answer, behind its four words */
  LIST_NAME: 64,
  /** INFO flag: FILE READ STREAM answers up to STREAM_MAX blocks to one request, and a request sent right behind the one being answered is queued (before this flag it was not safe) */
  FLAG_PIPELINE: 0x1000,
  STREAM_MAX: 8,
  STATUS: { OK: 0, BAD_CRC: 1, REFUSED: 2, RANGE: 3, FLASH: 4, VERIFY: 5, FILE: 6, BUSY: 7 },
  /** INFO flag: FLASH READ, in pieces of up to FLASH_MAX bytes */
  FLAG_FLASH: 0x08,
  FLASH_MAX: 0x1000,
  /** INFO flag: EXEC runs code in the stub buffer of data/exec.mjs and clears the instruction cache itself */
  FLAG_EXEC: 0x40,
  /** INFO flag: the update file on the card (KORG/<folder>/System/SYSTEM.VSB) can be read and written, nothing else of the card */
  FLAG_FILE: 0x10,
  /** INFO flag: plugin files can be written (PLUGIN BEGIN, SD:KORG/blechtribe/Plugin/<name>.blech) */
  FLAG_PLUGIN: 0x20,
  /** INFO flag: the sample file Sample/e2sSample.all and its temp file can be read, written, copied between, checked and deleted */
  FLAG_SAMPLE: 0x80,
  /** bit 30 of a FILE offset: Sample/e2sSample.all; with bit 31 as well Sample/e2sSample.tmp */
  FILE_SAMPLE: 0x40000000,
  /** INFO flag: FILE READ knows bit 29 of an offset, so it can read e2sFx.all (FILE_FX); never on the blue Electribe 2 */
  FLAG_FX_READ: 0x100,
  /** INFO flag: the firmware has DEV MODE (the Sampler's BLECH menu), which lets a write into the firmware image pass; never on the blue Electribe 2 */
  FLAG_DEV: 0x200,
  /** INFO flag: DEV MODE is on right now (set at run time, off after every power-on) */
  FLAG_DEV_ON: 0x400,
  /** bit 29 of a FILE offset: only with bit 30 (FILE_FX); without it the firmware refuses the offset */
  FILE_FX_BIT: 0x20000000,
  /** bits 30 and 29 of a FILE offset: KORG/blechtribe/Presets/e2sFx.all. Read up to SAMPLE_LIMIT; written up to FX_LIMIT where INFO has FLAG_FX_WRITE (before, FILE BEGIN says out of range) */
  FILE_FX: 0x60000000,
  /** INFO flag: FILE BEGIN takes e2sFx.all (bits 30 and 29), offset 0 makes the file anew and its folder when missing */
  FLAG_FX_WRITE: 0x800,
  /** the largest offset + length of a write of e2sFx.all (src/fx-collection.mjs MAX_FILE) */
  FX_LIMIT: 0x500000,
  /** the largest offset + length on a sample file */
  SAMPLE_LIMIT: 0x10000000,
  /** the most bytes one FILE COPY or FILE CRC works on */
  COPY_MAX: 0x40000,
  /** characters of a plugin file's name: letters, digits, "_" and "-" */
  NAME_MAX: 16,
  /** the largest offset + length of the update file: the size of a VSB */
  FILE_LIMIT: 0x200100,
  /** bit 31 of a FILE offset: ORIGINAL.BIN beside SYSTEM.VSB, the unpatched file the next update starts from */
  FILE_OTHER: 0x80000000,
  VERSION: 1,
};
const STATUS_TEXT = { 1: "sysex.status.crc", 2: "sysex.status.refused", 3: "sysex.status.range", 4: "sysex.status.flash", 5: "sysex.status.verify", 6: "sysex.status.card", 7: "sysex.status.busy" };
// The code FILE READ and the DATA of a file write carry with status 6: FatFs' result, or 0x80/0x81 of tools/patch/blech_sysex.py.
const CARD_TEXT = { 1: "sysex.card.disk", 3: "sysex.card.notReady", 4: "sysex.card.noFile", 5: "sysex.card.noPath", 6: "sysex.card.badName", 7: "sysex.card.denied", 8: "sysex.card.exists", 13: "sysex.card.noFs", 0x80: "sysex.card.never", 0x81: "sysex.card.full" };
const statusText = (status, code) => {
  if (status === BLECH.STATUS.FILE && code) return text("sysex.status.cardWhy", { why: text(CARD_TEXT[code] ?? "sysex.card.other"), code });
  return STATUS_TEXT[status] ? text(STATUS_TEXT[status]) : text("sysex.status.other", { status });
};

export const head = (channel, model = DEVICE_ID) => {
  if (!Number.isInteger(channel) || channel < 0 || channel > 15) throw new RangeError(`channel ${channel}`);
  if (![0x23, 0x24].includes(model)) throw new RangeError(`model ${model}`);
  return [0x42, 0x30 + channel, 0x00, 0x01, model];
};

const frame = body => [0xf0, ...body, 0xf7];

export const search = () => frame([0x42, 0x50, 0x00, 0x00]);

/** A reply problem, with a reason the page can show (a text, src/text.mjs). */
export class ReplyError extends TextError {
  constructor(key, vars) { super(key, vars); this.name = "ReplyError"; }
}

/** A BLECH answer that is not a plain ok: `status` is the device's, `code` the card's reason with status 6 (0 when the reply has none), `retry` says that nothing was written and the block may be sent again. */
export class BlechError extends ReplyError {
  constructor(status, what, code = 0) {
    super("sysex.blech", { what, status: statusText(status, code) });
    this.name = "BlechError";
    this.status = status;
    this.code = code;
    this.retry = status === BLECH.STATUS.BAD_CRC;
  }
}

/** MIDI realtime bytes arrive on the same line and are not part of any reply. */
export const isRealtime = data => data.length === 1 && data[0] >= 0xf8;

function checkFrame(msg) {
  const data = Array.from(msg);
  if (data[0] !== 0xf0 || data[data.length - 1] !== 0xf7) throw new ReplyError("sysex.notSysex");
  return data;
}

/**
 * The search reply starts F0 42 50 01; byte 4 is the global channel and
 * byte 6 the model, 0x24 for the Sampler. Bytes 10 and 11 read 2 and 2 on a
 * Sampler 2.02 with Hacktribe, and the reply is 15 bytes long
 * (measure:2026-10-08/geraeteprotokoll). That does not identify a build;
 * the session checks RAM fingerprints for that.
 */
export function parseSearch(msg) {
  const d = checkFrame(msg);
  if (d.length < 13 || d[1] !== 0x42 || d[2] !== 0x50 || d[3] !== 0x01) throw new ReplyError("sysex.search");
  return { channel: d[4] & 0x0f, model: d[6], sampler: d[6] === DEVICE_ID, version: [d[10], d[11]] };
}

/** What kind of reply a message is, so a stray one is never taken for another. */
export function classify(msg, channel) {
  const d = Array.from(msg);
  if (d[0] !== 0xf0 || d[d.length - 1] !== 0xf7) return "other";
  if (d[1] === 0x42 && d[2] === 0x50 && d[3] === 0x01) return "search";
  // the Sampler's model byte, or the blue Electribe 2's for BLECH's own replies (its update file goes the same way)
  const ours = channel != null && [DEVICE_ID, 0x23].some(model => head(channel, model).every((b, i) => d[1 + i] === b));
  if (!ours) return "other";
  if (d[5] !== DEVICE_ID && ![BLECH.R_INFO, BLECH.R_READ, BLECH.R_BEGIN, BLECH.R_DATA, BLECH.R_FLASH, BLECH.R_EXEC, BLECH.R_FILE_READ, BLECH.R_FILE_BEGIN, BLECH.R_FILE_COPY, BLECH.R_FILE_DELETE, BLECH.R_FILE_CRC, BLECH.R_FOLDER_LIST, BLECH.R_FX_SLOT, BLECH.R_CARD, FUNC.STORED_PATTERN_DUMP, FUNC.GLOBAL_DUMP].includes(d[6])) return "other";
  return { [READ_REPLY]: "read", [FUNC.PATTERN_DUMP]: "pattern", [FUNC.STORED_PATTERN_DUMP]: "stored-pattern", [FUNC.GLOBAL_DUMP]: "global", [WRITE_ACK]: "ack", [PATTERN_ACK]: "ack",
    [BLECH.R_INFO]: "blech-info", [BLECH.R_READ]: "blech-read", [BLECH.R_BEGIN]: "blech-begin", [BLECH.R_DATA]: "blech-data",
    [BLECH.R_FILE_READ]: "blech-file-read", [BLECH.R_FILE_BEGIN]: "blech-file-begin", [BLECH.R_FLASH]: "blech-flash", [BLECH.R_EXEC]: "blech-exec",
    [BLECH.R_FILE_COPY]: "blech-file-copy", [BLECH.R_FILE_DELETE]: "blech-file-delete", [BLECH.R_FILE_CRC]: "blech-file-crc",
    [BLECH.R_FOLDER_LIST]: "blech-folder-list", [BLECH.R_FX_SLOT]: "blech-fx-slot", [BLECH.R_TRANSFER]: "blech-transfer", [BLECH.R_CARD]: "blech-card" }[d[6]] ?? "other";
}

function checkHead(d, channel, func, model = DEVICE_ID) {
  const h = head(channel, model);
  for (let i = 0; i < h.length; i++) {
    if (d[1 + i] !== h[i]) throw new ReplyError("sysex.channel", { channel: channel + 1 });
  }
  if (d[6] !== func) throw new ReplyError("sysex.func", { got: d[6].toString(16), want: func.toString(16) });
}

export function parseAck(msg, channel, func = WRITE_ACK) {
  const data = checkFrame(msg);
  checkHead(data, channel, func);
  if (data.length !== 8) throw new ReplyError("sysex.ackLength");
  return data;
}

function decodeExact(d, from, size, what) {
  const bytes = syxDec(d.slice(from, -1));
  if (bytes.length !== size) throw new ReplyError("sysex.size", { what, got: bytes.length, want: size });
  return Uint8Array.from(bytes);
}

export const patternRequest = channel => frame([...head(channel), FUNC.PATTERN_REQUEST]);

export function patternDump(channel, block) {
  if (block.length !== PATTERN_SIZE) throw new RangeError(`a pattern is ${PATTERN_SIZE} bytes, got ${block.length}`);
  return frame([...head(channel), FUNC.PATTERN_DUMP, ...syxEnc(block)]);
}

export function parsePatternDump(msg, channel) {
  const d = checkFrame(msg);
  checkHead(d, channel, FUNC.PATTERN_DUMP);
  return decodeExact(d, 7, PATTERN_SIZE, text("sysex.op.patternDump"));
}

/**
 * Pattern `n` (0-based) as it is stored in the flash, Korg's own request on every firmware and both colours. Like the request for the
 * current pattern it gets no answer while the sequencer runs (docs/hintergrund/korg-sysex.md).
 */
export const storedPatternRequest = (channel, n, model = DEVICE_ID) => frame([...head(channel, model), FUNC.STORED_PATTERN_REQUEST, n & 0x7f, n >> 7]);

export function parseStoredPattern(msg, channel, model = DEVICE_ID) {
  const d = checkFrame(msg);
  checkHead(d, channel, FUNC.STORED_PATTERN_DUMP, model);
  return { number: d[7] | (d[8] << 7), block: decodeExact(d, 9, PATTERN_SIZE, text("sysex.op.patternDump")) };
}

export const globalRequest = (channel, model = DEVICE_ID) => frame([...head(channel, model), FUNC.GLOBAL_REQUEST]);

export function globalDump(channel, block) {
  if (block.length !== GLOBAL_SIZE) throw new RangeError(`the global block is ${GLOBAL_SIZE} bytes, got ${block.length}`);
  return frame([...head(channel), FUNC.GLOBAL_DUMP, ...syxEnc(block)]);
}

export function parseGlobalDump(msg, channel, model = DEVICE_ID) {
  const d = checkFrame(msg);
  checkHead(d, channel, FUNC.GLOBAL_DUMP, model);
  return decodeExact(d, 7, GLOBAL_SIZE, text("sysex.op.globalDump"));
}

export const readRam = (channel, addr, length) =>
  frame([...head(channel), FUNC.READ_RAM, ...syxEnc([...u32le(addr), ...u32le(length)])]);

export function parseReadRam(msg, channel, length) {
  const d = checkFrame(msg);
  checkHead(d, channel, READ_REPLY);
  if (d[7] !== READ_ECHO[0] || d[8] !== READ_ECHO[1]) throw new ReplyError("sysex.readEcho");
  return decodeExact(d, 9, length, text("sysex.op.read"));
}

/** Read flash, never at or past FLASH_END. */
export function readFlash(channel, addr, length) {
  if (!Number.isInteger(addr) || !Number.isInteger(length) || addr < 0 || length <= 0 || addr + length > FLASH_END) {
    throw new RangeError(`flash read 0x${addr.toString(16)}+0x${length.toString(16)} reaches past 0x${FLASH_END.toString(16)}, where the device stops answering`);
  }
  return frame([...head(channel), FUNC.READ_FLASH, ...syxEnc([...u32le(addr), ...u32le(length)])]);
}

export function parseReadFlash(msg, channel, length) {
  const d = checkFrame(msg);
  checkHead(d, channel, READ_REPLY);
  if (d[7] !== FLASH_ECHO[0] || d[8] !== FLASH_ECHO[1]) throw new ReplyError("sysex.flashEcho");
  return decodeExact(d, 9, length, text("sysex.op.flashRead"));
}

export const writeRamAddress = (channel, addr, length) =>
  frame([...head(channel), FUNC.WRITE_ADDR, ...syxEnc([...u32le(addr), ...u32le(length)])]);

export const writeRamData = (channel, bytes) =>
  frame([...head(channel), FUNC.WRITE_DATA, ...syxEnc(bytes)]);

/** Run code at a RAM address. The payload is the address and a zero word, as measured (measure:2026-10-08/led-execute). */
export const execute = (channel, addr) =>
  frame([...head(channel), FUNC.EXECUTE, ...syxEnc([...u32le(addr), ...u32le(0)])]);

const words = (...values) => values.flatMap(u32le);
const blechFrame = (channel, func, payload = [], model = DEVICE_ID) => frame([...head(channel, model), func, ...syxEnc(payload)]);

export const blechInfo = (channel, model = DEVICE_ID) => blechFrame(channel, BLECH.INFO, [], model);
export const blechRead = (channel, addr, length, model = DEVICE_ID) => blechFrame(channel, BLECH.READ, words(addr, length), model);
export const blechBegin = (channel, addr, length, crc, model = DEVICE_ID) => blechFrame(channel, BLECH.BEGIN, words(addr, length, crc), model);
export const blechData = (channel, bytes, model = DEVICE_ID) => blechFrame(channel, BLECH.DATA, bytes, model);
/** The update file on the card: `length` bytes from `offset`; and the announcement of a write to it (DATA follows as for RAM). */
export const blechFlash = (channel, addr, length, model = DEVICE_ID) => blechFrame(channel, BLECH.FLASH, words(addr, length), model);
export const blechExec = (channel, addr, arg = 0, model = DEVICE_ID) => blechFrame(channel, BLECH.EXEC, words(addr, arg), model);
export const blechFileRead = (channel, offset, length, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_READ, words(offset, length), model);
export const blechFileBegin = (channel, offset, length, crc, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_BEGIN, words(offset, length, crc), model);
/** `count` blocks of `length` bytes from `offset`, one FILE READ answer each, one behind the other (needs BLECH.FLAG_PIPELINE). */
export const blechFileReadStream = (channel, offset, length, count, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_READ_STREAM, words(offset, length, count), model);
/** The sample file commands: `source` and `target` are FILE offsets with their selector bits (FILE_SAMPLE, and FILE_OTHER for the temp file). */
export const blechFileCopy = (channel, source, target, length, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_COPY, words(source, target, length), model);
export const blechFileDelete = (channel, selector, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_DELETE, words(selector), model);
export const blechFileCrc = (channel, offset, length, model = DEVICE_ID) => blechFrame(channel, BLECH.FILE_CRC, words(offset, length), model);
/** A plugin file's name as the device takes it, or null: 1 to NAME_MAX letters, digits, "_" or "-". */
export const pluginName = name => (typeof name === "string" && new RegExp(`^[A-Za-z0-9_-]{1,${BLECH.NAME_MAX}}$`).test(name) ? name : null);
/** The announcement of a write to a plugin file; the answer is the one of FILE BEGIN, DATA follows the same way. */
export function blechPluginBegin(channel, offset, length, crc, name, model = DEVICE_ID) {
  if (!pluginName(name)) throw new RangeError(`plugin name ${name}`);
  const raw = Array.from(name, c => c.charCodeAt(0));
  return blechFrame(channel, BLECH.PLUGIN_BEGIN, [...words(offset, length, crc), ...raw, ...new Array(BLECH.NAME_MAX - raw.length).fill(0)], model);
}

/** A request for entry `index` of KORG/blechtribe/System (FLAG_BOOT_FILES), or of KORG/blechtribe/Media with `folder` LIST_MEDIA (FLAG_MEDIA_FILES). */
export const blechFolderList = (channel, index, model = DEVICE_ID, folder = 0) => blechFrame(channel, BLECH.FOLDER_LIST, words(index, folder), model);

/** The kinds of FX SLOT: 1 the insert effects, 2 the master effects. */
export const FX_SLOT_KIND = { ifx: 1, mfx: 2 };
/** A request for place `slot` (1-based) of the `kind` ("ifx" or "mfx") menu (FLAG_FX_SLOT). */
export function blechFxSlot(channel, kind, slot, model = DEVICE_ID) {
  if (!FX_SLOT_KIND[kind]) throw new RangeError(`effect kind ${kind}`);
  return blechFrame(channel, BLECH.FX_SLOT, words(FX_SLOT_KIND[kind], slot), model);
}
/** The number of bytes the coming file writes put onto the card (FLAG_TRANSFER), with TRANSFER_READ those of the coming file read (FLAG_TRANSFER_READ), 0 when they end early. */
export const blechTransfer = (channel, total, model = DEVICE_ID) => blechFrame(channel, BLECH.TRANSFER, words(total), model);

/** A CARD request (FLAG_CARD): `op` of CARD_OP, `path` the bytes of the path from the card's root, `more` the new name of RENAME. */
export function blechCard(channel, op, path, { a = 0, b = 0, c = 0, more = [], model = DEVICE_ID } = {}) {
  const body = [...path, 0, ...more, 0];
  if (body.length > BLECH.CARD_TEXT) throw new RangeError(`card path of ${body.length} bytes`);
  return blechFrame(channel, BLECH.CARD, [...words(op, a, b, c), ...body, ...new Array(BLECH.CARD_TEXT - body.length).fill(0)], model);
}

/** The names of BLECH's commands in its reply errors. */
const READ = text("sysex.op.blechRead");
const FLASH_READ = text("sysex.op.blechFlashRead");
const EXEC_OP = text("sysex.op.blechExec");
const FILE_READ = text("sysex.op.fileRead");
const FILE_WRITE = text("sysex.op.fileWrite");
const FILE_COPY = text("sysex.op.fileCopy");
const FILE_DELETE = text("sysex.op.fileDelete");
const FILE_CHECK = text("sysex.op.fileCheck");
const FOLDER_LIST = text("sysex.op.folderList");
const CARD_OP = text("sysex.op.card");
const FX_SLOT = text("sysex.op.fxSlot");
const WRITE_ADDRESS = text("sysex.op.blechWriteAddress");
const WRITE_DATA = text("sysex.op.blechWriteData");

function blechWords(msg, channel, func, count, what, model = DEVICE_ID) {
  const d = checkFrame(msg);
  checkHead(d, channel, func, model);
  const payload = syxDec(d.slice(7, -1));
  if (payload.length < count * 4) throw new ReplyError("sysex.short", { what });
  return { payload, word: i => readU32le(payload, i * 4) };
}

/** What the device says about itself: protocol version, flags (1 read, 2 write, 4 CRC-32, 8 FLASH READ), the largest block and the CRC of its protection table. */
export function parseBlechInfo(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_INFO, 5, "BLECH INFO", model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), "BLECH INFO");
  return { version: word(1), flags: word(2), maxBlock: word(3), tableCrc: word(4) };
}

/** The bytes of a READ answer, checked against the length asked for and the CRC the device sent. */
export function parseBlechRead(msg, channel, length, model = DEVICE_ID) {
  const { payload, word } = blechWords(msg, channel, BLECH.R_READ, 4, READ, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), READ);
  const bytes = Uint8Array.from(payload.slice(16));
  if (bytes.length !== length || word(2) !== length) throw new ReplyError("sysex.size", { what: READ, got: bytes.length, want: length });
  if (crc32(bytes) !== word(3)) throw new BlechError(BLECH.STATUS.BAD_CRC, READ);
  return bytes;
}

/** The bytes of a FLASH READ answer, checked like a READ. */
export function parseBlechFlash(msg, channel, length, model = DEVICE_ID) {
  const { payload, word } = blechWords(msg, channel, BLECH.R_FLASH, 4, FLASH_READ, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FLASH_READ);
  const bytes = payload.slice(16, 16 + length);
  if (word(2) !== length || bytes.length !== length) throw new ReplyError("sysex.size.colon", { what: FLASH_READ, got: bytes.length, want: length });
  if (crc32(bytes) !== word(3)) throw new BlechError(BLECH.STATUS.BAD_CRC, FLASH_READ);
  return Uint8Array.from(bytes);
}

/** What the code EXEC ran returned in r0. */
export function parseBlechExec(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_EXEC, 3, EXEC_OP, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), EXEC_OP);
  return { addr: word(1), result: word(2) };
}

/** A FILE READ answer: the bytes, checked against the length and the CRC, and the size of the whole file. */
export function parseBlechFileRead(msg, channel, length, model = DEVICE_ID) {
  const { payload, word } = blechWords(msg, channel, BLECH.R_FILE_READ, 5, FILE_READ, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FILE_READ, word(0) === BLECH.STATUS.FILE ? word(3) : 0);
  const bytes = Uint8Array.from(payload.slice(20));
  if (bytes.length !== word(2) || word(2) > length) throw new ReplyError("sysex.size", { what: FILE_READ, got: bytes.length, want: word(2) });
  if (crc32(bytes) !== word(3)) throw new BlechError(BLECH.STATUS.BAD_CRC, FILE_READ);
  return { offset: word(1), bytes, size: word(4) };
}

/** True when a FILE READ answer ends a stream: the device says no, or the block is shorter than asked (the end of the file). The CRC is not looked at. */
export function fileReadEnds(msg, channel, length, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_READ, 5, FILE_READ, model);
  return word(0) !== BLECH.STATUS.OK || word(2) < length;
}

/** The five words of a CARD answer and the bytes behind them; anything but ok is thrown with the card's reason as `code`. */
export function parseBlechCard(msg, channel, model = DEVICE_ID) {
  const { payload, word } = blechWords(msg, channel, BLECH.R_CARD, 5, CARD_OP, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), CARD_OP, word(0) === BLECH.STATUS.FILE ? word(3) : 0);
  return { words: [0, 1, 2, 3, 4].map(word), bytes: Uint8Array.from(payload.slice(20)) };
}

/** A block of a CARD READ, checked against its length and CRC, and the size of the whole file. */
export function parseBlechCardRead(msg, channel, length, model = DEVICE_ID) {
  const { words: [, offset, count, crc, size], bytes } = parseBlechCard(msg, channel, model);
  if (bytes.length !== count || count > length) throw new ReplyError("sysex.size", { what: CARD_OP, got: bytes.length, want: count });
  if (crc32(bytes) !== crc) throw new BlechError(BLECH.STATUS.BAD_CRC, CARD_OP);
  return { offset, bytes, size };
}

/** True when a CARD READ answer ends a stream, as fileReadEnds. */
export function cardReadEnds(msg, channel, length, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_CARD, 5, CARD_OP, model);
  return word(0) !== BLECH.STATUS.OK || word(2) < length;
}

/** The answer to CARD's BEGIN: ok, or why not, with the card's reason where it made the upload file at once. */
export function parseBlechCardBegin(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_BEGIN, 3, CARD_OP, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), CARD_OP, word(0) === BLECH.STATUS.FILE ? word(2) : 0);
}

/** The answer to FILE BEGIN: ok, or why the write was refused before any byte was sent. */
export function parseBlechFileBegin(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_BEGIN, 3, FILE_WRITE, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FILE_WRITE);
  return { offset: word(1), length: word(2) };
}

/**
 * The answer to FOLDER LIST: one entry of the folder, `{ name, size, folder }`, or null when the folder has no entry at that index. A card
 * error (no folder: FatFs FR_NO_PATH) is thrown with its FatFs result as `code`.
 */
export function parseBlechFolderList(msg, channel, model = DEVICE_ID) {
  const { payload, word } = blechWords(msg, channel, BLECH.R_FOLDER_LIST, 4, FOLDER_LIST, model);
  if (word(0) === BLECH.STATUS.RANGE) return null;
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FOLDER_LIST, word(0) === BLECH.STATUS.FILE ? word(3) : 0);
  const raw = payload.slice(16, 16 + BLECH.LIST_NAME);
  const end = raw.indexOf(0);
  return { name: String.fromCharCode(...(end < 0 ? raw : raw.slice(0, end))), size: word(2), folder: !!(word(3) & 0x10) };
}

/** The answer to FX SLOT: the place asked for and how long the menu is now; a refusal (out of range, no preset tables) is thrown. */
export function parseBlechFxSlot(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FX_SLOT, 4, FX_SLOT, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FX_SLOT);
  return { kind: word(1), slot: word(2), count: word(3) };
}

/** The answer to FILE COPY: the bytes copied and the CRC-32 of them. */
export function parseBlechFileCopy(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_COPY, 3, FILE_COPY, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FILE_COPY);
  return { copied: word(1), crc: word(2) };
}

/** The answer to FILE DELETE. */
export function parseBlechFileDelete(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_DELETE, 2, FILE_DELETE, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FILE_DELETE);
}

/** The answer to FILE CRC: the offset, the bytes read and their CRC-32. */
export function parseBlechFileCrc(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_FILE_CRC, 4, FILE_CHECK, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), FILE_CHECK);
  return { offset: word(1), length: word(2), crc: word(3) };
}

/** The answer to BEGIN: ok, or the reason the write was refused before any byte was sent. */
export function parseBlechBegin(msg, channel, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_BEGIN, 3, WRITE_ADDRESS, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), WRITE_ADDRESS);
  return { addr: word(1), length: word(2) };
}

/** The answer to DATA: ok with the CRC the device read back, which has to be the one that was sent. */
export function parseBlechData(msg, channel, crc, model = DEVICE_ID) {
  const { word } = blechWords(msg, channel, BLECH.R_DATA, 4, WRITE_DATA, model);
  if (word(0) !== BLECH.STATUS.OK) throw new BlechError(word(0), WRITE_DATA, word(0) === BLECH.STATUS.FILE ? word(3) : 0);
  if (word(3) !== crc) throw new BlechError(BLECH.STATUS.VERIFY, WRITE_DATA);
  return { addr: word(1), length: word(2), crc: word(3) };
}

/** The 8-byte acknowledgement Hacktribe sends for a write, which a BLECH write is reported as, so that a recording replays on either. */
export const ackFor = channel => frame([...head(channel), WRITE_ACK]);

/** CRC-32 as the device computes it, for the one who builds the DATA message. */
export { crc32 };

/**
 * The same message for another global channel: only the channel byte of the
 * header changes, every other byte stays. The device search carries no
 * channel and comes back unchanged.
 */
export function withChannel(msg, channel) {
  const d = Array.from(msg);
  if (d[0] !== 0xf0 || d[d.length - 1] !== 0xf7) throw new ReplyError("sysex.incomplete");
  if (d[1] === 0x42 && d[2] === 0x50) return d;
  const h = head(channel);
  if (d[1] !== h[0] || (d[2] & 0xf0) !== 0x30 || d.slice(3, 6).some((b, i) => b !== h[2 + i])) throw new ReplyError("sysex.head");
  return [d[0], ...h, ...d.slice(6)];
}

/** What a message asks for, read back from its bytes; for reports and tests. */
export function describeMessage(msg) {
  const d = Array.from(msg);
  if (d[1] === 0x42 && d[2] === 0x50) return { kind: "search" };
  const func = d[6];
  const payload = syxDec(d.slice(7, -1));
  // BLECH's commands mean what Hacktribe's do for the rules that look at a message: a read, the announcement of a write, its data.
  if (func === BLECH.INFO) return { kind: "blech-info", channel: d[2] - 0x30, length: 0 };
  if (func === BLECH.READ || func === BLECH.BEGIN) return { kind: func === BLECH.READ ? "read-ram" : "write-address", channel: d[2] - 0x30, addr: readU32le(payload, 0), length: readU32le(payload, 4) };
  if (func === BLECH.DATA) return { kind: "write-data", channel: d[2] - 0x30, length: payload.length };
  if (func === BLECH.FILE_READ || func === BLECH.FILE_READ_STREAM || func === BLECH.FILE_BEGIN || func === BLECH.PLUGIN_BEGIN) return { kind: func === BLECH.FILE_READ || func === BLECH.FILE_READ_STREAM ? "file-read" : "file-write", channel: d[2] - 0x30, offset: readU32le(payload, 0), length: readU32le(payload, 4) };
  if (func === FUNC.EXECUTE || func === BLECH.EXEC) return { kind: "execute", channel: d[2] - 0x30, addr: readU32le(payload, 0), length: 0 };
  if (func === BLECH.FLASH) return { kind: "read-flash", channel: d[2] - 0x30, addr: readU32le(payload, 0), length: readU32le(payload, 4) };
  if (func === FUNC.READ_RAM || func === FUNC.WRITE_ADDR || func === FUNC.READ_FLASH) {
    const kind = { [FUNC.READ_RAM]: "read-ram", [FUNC.WRITE_ADDR]: "write-address", [FUNC.READ_FLASH]: "read-flash" }[func];
    return { kind, channel: d[2] - 0x30, addr: readU32le(payload, 0), length: readU32le(payload, 4) };
  }
  const kinds = { 0x10: "pattern-request", 0x40: "pattern-dump", 0x1c: "stored-pattern-request", 0x4c: "stored-pattern-dump", 0x0e: "global-request", 0x51: "global-dump", 0x54: "write-data", 0x57: "execute" };
  return { kind: kinds[func] ?? "unknown", channel: d[2] - 0x30, length: payload.length };
}
