/**
 * The card of the simulated device (src/device.mjs, option `cardFiles`): folders and files in memory, and CARD as the firmware answers
 * it (tools/patch/card_files.py). `free` bytes are left on it, `busy` stands for a running recording.
 */
import { readU32le, u32le } from "./bytes.mjs";
import { BLECH, crc32 } from "./protocol.mjs";

const S = BLECH.STATUS;
const OP = BLECH.CARD_OP;
const FR = { NO_FILE: 4, NO_PATH: 5, BAD_NAME: 6, DENIED: 7, EXISTS: 8, FULL: 0x81 };
const UPLOAD = ["KORG", "blechtribe", "upload.tmp"];
const CLUSTER = 0x8000;
const LIST_BYTES = 0x2000;
const SAMPLES = /^KORG(\/blechtribe(\/Sample(\/e2sSample\.all)?)?)?$/i;

const decode = bytes => new TextDecoder("shift_jis").decode(Uint8Array.from(bytes));

class Refusal extends Error {
  constructor(status, code = 0) { super(`status ${status}, ${code}`); this.status = status; this.code = code; }
}

export class SimCard {
  /** `files`: path -> bytes, or null for an empty folder. A name is given as text; `raw` of an entry overrides its bytes. */
  constructor(files = {}, { free = 1 << 28, busy = false } = {}) {
    this.root = new Map();
    this.free = free;
    this.busy = busy;
    for (const [path, bytes] of Object.entries(files)) this.put(path, bytes);
  }

  put(path, bytes) {
    const parts = path.split("/");
    const folder = this.folder(bytes ? parts.slice(0, -1) : parts, true);
    if (bytes) this.set(folder, parts.at(-1), { bytes: Uint8Array.from(bytes), when: 0x6c9f5b98 });
  }

  /** The bytes of a file, undefined when it is not there; for a test to look at. */
  get(path) {
    try { return this.find(path.split("/")).entry.bytes; } catch { return undefined; }
  }

  set(folder, name, entry) { folder.set(name.toUpperCase(), { ...entry, name }); }

  folder(parts, make = false) {
    let at = this.root;
    for (const part of parts) {
      let next = at.get(part.toUpperCase());
      if (!next && make) { this.set(at, part, { dir: new Map(), when: 0x6c9f5b98 }); next = at.get(part.toUpperCase()); }
      if (!next?.dir) throw new Refusal(S.FILE, FR.NO_PATH);
      at = next.dir;
    }
    return at;
  }

  find(parts) {
    if (!parts.length) throw new Refusal(S.FILE, FR.BAD_NAME);
    const folder = this.folder(parts.slice(0, -1));
    const entry = folder.get(parts.at(-1).toUpperCase());
    if (!entry) throw new Refusal(S.FILE, FR.NO_FILE);
    return { folder, entry };
  }

  /** The path of a request, split; out of range when the firmware's check would say so. */
  path(raw) {
    const parts = decode(raw).split("/").filter(Boolean);
    if (parts.some(p => /["*:<>?|\\\u0000-\u001f\u007f\ufffd]/u.test(p) || /^[. ]+$/.test(p))) throw new Refusal(S.RANGE);
    return parts;
  }

  /** The answers to one request: a list of [function, words, bytes]. `{ upload }` is a BEGIN the next DATA belongs to. */
  handle(payload, maxBlock) {
    if (payload.length < BLECH.CARD_REQUEST) return { replies: [] };
    const [op, a, b, c] = [0, 4, 8, 12].map(at => readU32le(payload, at));
    const body = payload.slice(16);
    const end = body.indexOf(0);
    const answer = (words, bytes = []) => ({ replies: [[BLECH.R_CARD, words, bytes]] });
    try {
      if (end < 0 || op > OP.MKDIR) throw new Refusal(S.RANGE);
      const parts = this.path(body.slice(0, end));
      if (this.busy && op >= OP.BEGIN) throw new Refusal(S.BUSY);
      switch (op) {
        case OP.LIST: return answer(...this.list(this.folder(parts), a));
        case OP.READ: return { replies: this.read(parts, a, b, c, maxBlock) };
        case OP.SPACE: return answer([0, op, Math.floor(this.free / CLUSTER), CLUSTER / 512, 0x4000]);
        case OP.BEGIN: return this.begin(a, b, c, maxBlock);
        case OP.COMMIT: this.commit(parts, a, b, c); break;
        case OP.RENAME: this.rename(parts, body.slice(end + 1)); break;
        case OP.DELETE: this.remove(parts); break;
        default: this.makeFolder(parts);
      }
      return answer([0, op, 0, 0, 0]);
    } catch (e) {
      if (!(e instanceof Refusal)) throw e;
      return op === OP.BEGIN ? { replies: [[BLECH.R_FILE_BEGIN, [e.status, a, e.code || b], []]] } : answer([e.status, op, 0, e.code, 0]);
    }
  }

  list(folder, first) {
    const rows = [...folder.values()];
    const out = [];
    let i = first;
    for (; i < rows.length; i++) {
      const { name, raw, dir, bytes, when } = rows[i];
      const text = raw ?? [...name].map(ch => ch.charCodeAt(0));
      const row = [...u32le(dir ? 0 : bytes.length), ...u32le(when ?? 0), dir ? 0x10 : 0x20, ...text, 0];
      while (row.length % 4) row.push(0);
      if (out.length + row.length > LIST_BYTES) break;
      out.push(...row);
    }
    return [[0, i < rows.length ? i : BLECH.CARD_LIST_END, out.length, crc32(Uint8Array.from(out)), 0], out];
  }

  read(parts, offset, length, count, maxBlock) {
    if (length > maxBlock || count < 1 || count > BLECH.STREAM_MAX) throw new Refusal(S.RANGE);
    const { entry } = this.find(parts);
    if (entry.dir) throw new Refusal(S.FILE, FR.NO_FILE);
    const replies = [];
    for (let i = 0; i < count; i++) {
      const at = offset + i * length;
      const bytes = entry.bytes.slice(Math.min(at, entry.bytes.length), at + length);
      replies.push([BLECH.R_CARD, [0, at, bytes.length, crc32(bytes), entry.bytes.length], bytes]);
      if (bytes.length < length) break;
    }
    return replies;
  }

  begin(offset, length, crc, maxBlock) {
    if (length > maxBlock || offset + length > BLECH.SAMPLE_LIMIT || (!length && offset)) throw new Refusal(S.RANGE);
    if (!length) this.write(0, new Uint8Array(0));
    return { replies: [[BLECH.R_FILE_BEGIN, [0, offset, length], []]], upload: length ? { offset, length, crc } : null };
  }

  /** The DATA of an upload block: the words of its answer. */
  data({ offset, length, crc }, payload) {
    const bytes = Uint8Array.from(payload.slice(0, length));
    if (crc32(bytes) !== crc) return [S.BAD_CRC, offset, length, crc32(bytes)];
    if (bytes.length > this.free) return [S.FILE, offset, length, FR.FULL];
    this.write(offset, bytes);
    return [0, offset, length, crc];
  }

  write(offset, bytes) {
    const folder = this.folder(UPLOAD.slice(0, -1), true);
    const old = offset ? folder.get(UPLOAD.at(-1).toUpperCase())?.bytes ?? new Uint8Array(0) : new Uint8Array(0);
    const next = new Uint8Array(Math.max(old.length, offset + bytes.length));
    next.set(old);
    next.set(bytes, offset);
    this.free -= next.length - old.length;
    this.set(folder, UPLOAD.at(-1), { bytes: next, when: 0 });
  }

  guard(parts) { if (SAMPLES.test(parts.join("/"))) throw new Refusal(S.REFUSED); }

  commit(parts, size, when, replace) {
    this.guard(parts);
    const { folder: from, entry } = this.find(UPLOAD);
    if (!parts.length) throw new Refusal(S.FILE, FR.BAD_NAME);
    const folder = this.folder(parts.slice(0, -1));
    if (entry.bytes.length !== size) throw new Refusal(S.VERIFY);
    const old = folder.get(parts.at(-1).toUpperCase());
    if (old?.dir) throw new Refusal(S.FILE, FR.DENIED);
    if (old && !replace) throw new Refusal(S.FILE, FR.EXISTS);
    from.delete(UPLOAD.at(-1).toUpperCase());
    if (old) this.free += old.bytes.length;
    this.set(folder, old?.name ?? parts.at(-1), { bytes: entry.bytes, when });
  }

  rename(parts, more) {
    this.guard(parts);
    const [name, ...rest] = this.path(more.slice(0, Math.max(more.indexOf(0), 0)));
    if (!name || rest.length) throw new Refusal(S.RANGE);
    const { folder, entry } = this.find(parts);
    const there = folder.get(name.toUpperCase());
    if (there && there !== entry) throw new Refusal(S.FILE, FR.EXISTS);
    folder.delete(parts.at(-1).toUpperCase());
    this.set(folder, name, { ...entry, raw: undefined });
  }

  remove(parts) {
    this.guard(parts);
    const { folder, entry } = this.find(parts);
    if (entry.dir?.size) throw new Refusal(S.FILE, FR.DENIED);
    this.free += entry.bytes?.length ?? 0;
    folder.delete(parts.at(-1).toUpperCase());
  }

  makeFolder(parts) {
    if (!parts.length) throw new Refusal(S.FILE, FR.BAD_NAME);
    const folder = this.folder(parts.slice(0, -1));
    if (folder.has(parts.at(-1).toUpperCase())) throw new Refusal(S.FILE, FR.EXISTS);
    this.set(folder, parts.at(-1), { dir: new Map(), when: 0 });
  }
}
