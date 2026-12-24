/**
 * One file out of a zip archive, for Korg's System Updater: the user can drop the zip as Korg ships it and the page takes
 * SYSTEM.VSB out of it. Stored and deflated entries (the browser's DecompressionStream, or inflateRaw where it is missing), read through the central
 * directory; no zip64, no encryption, which Korg's archives do not use. zipFiles is the other way, stored only.
 */
import { crc32 } from "./script/blob.mjs";

const u16 = (b, at) => b[at] | (b[at + 1] << 8);
const u32 = (b, at) => (b[at] | (b[at + 1] << 8) | (b[at + 2] << 16) | (b[at + 3] << 24)) >>> 0;

/** Whether the bytes start like a zip archive (a local file header). */
export const isZip = bytes => bytes.length >= 4 && u32(bytes, 0) === 0x04034b50;

// Raw deflate (RFC 1951) in plain JS for web views without DecompressionStream "deflate-raw" (Safari before 16.4,
// so the macOS app on older systems).
const LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
  4097, 6145, 8193, 12289, 16385, 24577];
const DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

/** Canonical Huffman code from code lengths: counts per length and symbols sorted by code. */
function huffman(lengths) {
  const counts = new Uint16Array(16), offsets = new Uint16Array(16), symbols = new Uint16Array(lengths.length);
  for (const l of lengths) counts[l]++;
  counts[0] = 0;
  for (let i = 1; i < 16; i++) offsets[i] = offsets[i - 1] + counts[i - 1];
  lengths.forEach((l, s) => { if (l) symbols[offsets[l]++] = s; });
  return { counts, symbols };
}

export function inflateRaw(src) {
  let out = new Uint8Array(Math.max(1024, src.length * 4)), size = 0, pos = 0, bit = 0;
  const need = n => {
    if (size + n <= out.length) return;
    const grown = new Uint8Array(Math.max(out.length * 2, size + n));
    grown.set(out.subarray(0, size));
    out = grown;
  };
  const bits = n => {
    let v = 0;
    for (let i = 0; i < n; i++) {
      if (pos >= src.length) throw new Error("Das Zip-Archiv ist unvollständig.");
      v |= ((src[pos] >> bit) & 1) << i;
      if (++bit === 8) { bit = 0; pos++; }
    }
    return v;
  };
  const decode = ({ counts, symbols }) => {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const count = counts[len];
      if (code - first < count) return symbols[index + code - first];
      index += count; first = (first + count) << 1; code <<= 1;
    }
    throw new Error("Das Zip-Archiv ist beschädigt.");
  };
  let fixed;
  for (let last = 0; !last;) {
    last = bits(1);
    const type = bits(2);
    if (type === 0) {
      if (bit) { bit = 0; pos++; }
      const len = src[pos] | (src[pos + 1] << 8);
      if (pos + 4 + len > src.length) throw new Error("Das Zip-Archiv ist unvollständig.");
      pos += 4;
      need(len);
      out.set(src.subarray(pos, pos + len), size);
      size += len; pos += len;
      continue;
    }
    let lit, dist;
    if (type === 1) {
      fixed ??= {
        lit: huffman(Array.from({ length: 288 }, (_, i) => (i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8))),
        dist: huffman(new Array(30).fill(5)),
      };
      ({ lit, dist } = fixed);
    } else if (type === 2) {
      const hlit = bits(5) + 257, hdist = bits(5) + 1, hclen = bits(4) + 4;
      const cl = new Array(19).fill(0);
      for (let i = 0; i < hclen; i++) cl[CL_ORDER[i]] = bits(3);
      const clCode = huffman(cl), lengths = [];
      while (lengths.length < hlit + hdist) {
        const sym = decode(clCode);
        if (sym < 16) lengths.push(sym);
        else if (sym === 16) {
          if (!lengths.length) throw new Error("Das Zip-Archiv ist beschädigt.");
          const prev = lengths[lengths.length - 1];
          for (let n = 3 + bits(2); n; n--) lengths.push(prev);
        } else for (let n = sym === 17 ? 3 + bits(3) : 11 + bits(7); n; n--) lengths.push(0);
      }
      if (lengths.length > hlit + hdist) throw new Error("Das Zip-Archiv ist beschädigt.");
      lit = huffman(lengths.slice(0, hlit));
      dist = huffman(lengths.slice(hlit));
    } else throw new Error("Das Zip-Archiv ist beschädigt.");
    for (;;) {
      const sym = decode(lit);
      if (sym < 256) { need(1); out[size++] = sym; continue; }
      if (sym === 256) break;
      const li = sym - 257;
      if (li >= 29) throw new Error("Das Zip-Archiv ist beschädigt.");
      const len = LEN_BASE[li] + bits(LEN_EXTRA[li]);
      const di = decode(dist);
      if (di >= 30) throw new Error("Das Zip-Archiv ist beschädigt.");
      const back = DIST_BASE[di] + bits(DIST_EXTRA[di]);
      if (back > size) throw new Error("Das Zip-Archiv ist beschädigt.");
      need(len);
      for (let i = 0; i < len; i++, size++) out[size] = out[size - back];
    }
  }
  return out.slice(0, size);
}

async function inflate(bytes) {
  if (typeof DecompressionStream !== "function") return inflateRaw(bytes);
  let stream;
  try { stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw")); } catch { return inflateRaw(bytes); }
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/**
 * {name, bytes} of the first entry whose path `wanted` accepts (default: a SYSTEM.VSB, not the "__MACOSX" copies),
 * or null when there is none. Throws on an archive it cannot read.
 */
export async function unzipEntry(zip, wanted = name => /(^|\/)SYSTEM\.VSB$/i.test(name) && !name.startsWith("__MACOSX/")) {
  return (await unzipEntries(zip, wanted, 1))[0] ?? null;
}

/** Every entry whose path `wanted` accepts, at most `limit`, each {name, bytes}, in the archive's order. Throws like unzipEntry. */
export async function unzipEntries(zip, wanted, limit = Infinity) {
  const found = [];
  let end = -1;
  for (let at = zip.length - 22; at >= Math.max(0, zip.length - 22 - 0xffff); at--) {
    if (u32(zip, at) === 0x06054b50) { end = at; break; }
  }
  if (end < 0) throw new Error("Das ist kein lesbares Zip-Archiv.");
  const count = u16(zip, end + 10);
  let at = u32(zip, end + 16);
  for (let i = 0; i < count && found.length < limit; i++) {
    if (at + 46 > zip.length || u32(zip, at) !== 0x02014b50) throw new Error("Das Inhaltsverzeichnis des Zip-Archivs ist beschädigt.");
    const method = u16(zip, at + 10), packed = u32(zip, at + 20), size = u32(zip, at + 24);
    const nameLength = u16(zip, at + 28), extra = u16(zip, at + 30), comment = u16(zip, at + 32), local = u32(zip, at + 42);
    const name = new TextDecoder().decode(zip.subarray(at + 46, at + 46 + nameLength));
    at += 46 + nameLength + extra + comment;
    if (!wanted(name)) continue;
    if (u32(zip, local) !== 0x04034b50) throw new Error("Das Zip-Archiv ist beschädigt.");
    const start = local + 30 + u16(zip, local + 26) + u16(zip, local + 28);
    const data = zip.subarray(start, start + packed);
    if (data.length !== packed) throw new Error("Das Zip-Archiv ist unvollständig.");
    const bytes = method === 0 ? Uint8Array.from(data) : method === 8 ? await inflate(data) : null;
    if (!bytes) throw new Error(`${name} ist im Zip-Archiv mit einem unbekannten Verfahren gepackt.`);
    if (bytes.length !== size) throw new Error(`${name} hat ausgepackt nicht die erwartete Größe.`);
    found.push({ name, bytes });
  }
  return found;
}

/**
 * The firmware files of a chosen file {name, bytes}: out of a zip SYSTEM.VSB or the ESX-1's .BFS, .BSS and .BDS, without
 * the "__MACOSX" copies; any other file as it is.
 */
export async function unzipFirmware({ name, bytes }) {
  if (!isZip(bytes)) return [{ name, bytes }];
  const entries = await unzipEntries(bytes, path => /(^|\/)(SYSTEM\.VSB|[^/]+\.(BFS|BSS|BDS))$/i.test(path) && !path.startsWith("__MACOSX/"));
  return entries.map(entry => ({ name: entry.name.split("/").pop(), bytes: entry.bytes }));
}

/** A zip of `files` ({ name, bytes }), stored: WAVs hardly shrink. */
export function zipFiles(files) {
  const names = files.map(f => new TextEncoder().encode(f.name));
  const out = new Uint8Array(files.reduce((sum, f, i) => sum + 30 + 46 + 2 * names[i].length + f.bytes.length, 22));
  const view = new DataView(out.buffer);
  const offsets = [];
  let at = 0;
  const put16 = n => { view.setUint16(at, n, true); at += 2; };
  const put32 = n => { view.setUint32(at, n, true); at += 4; };
  const put = bytes => { out.set(bytes, at); at += bytes.length; };
  // version, flags (UTF-8 names), stored, time, date (1980-01-01), CRC-32, both sizes, name length, extra length
  const facts = i => { put16(20); put16(0x800); put16(0); put16(0); put16(0x21); put32(crcs[i]); put32(files[i].bytes.length); put32(files[i].bytes.length); put16(names[i].length); put16(0); };
  const crcs = files.map(f => crc32(f.bytes));
  files.forEach((f, i) => { offsets.push(at); put32(0x04034b50); facts(i); put(names[i]); put(f.bytes); });
  const directory = at;
  files.forEach((_, i) => { put32(0x02014b50); put16(20); facts(i); put16(0); put16(0); put16(0); put32(0); put32(offsets[i]); put(names[i]); });
  const size = at - directory;
  put32(0x06054b50); put16(0); put16(0); put16(files.length); put16(files.length); put32(size); put32(directory); put16(0);
  return out;
}
