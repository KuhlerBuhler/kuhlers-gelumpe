import { createServer } from "node:http";
import { join } from "node:path";
import { SimDevice } from "../../../src/device.mjs";
import { syxDec, syxEnc, u32le, readU32le } from "../../../src/bytes.mjs";

// A stand-in for tools/emu/server.py: same routes, same events, no firmware.
// The Python service itself is tested in tools/emu/test_server.py.
export const TOKEN = "e2e-token";

/** @param {string} origin the page origin allowed by CORS; @param {{sdDir: string}} opts the folder reported for the card */
export function fakeService(origin, { sdDir = "" } = {}) {
  const seen = { firmware: 0, flash: 0, start: null, inputs: [], midi: [], exec: [], sd: 0, sdCalls: [] };
  // The files by their path, folders null: the emulator's own card, and the copy of a real one with what it was at the start.
  const card = { inserted: false, own: { "KORG/hacktribe/Pattern": null, "KORG/hacktribe/own.txt": [1] }, copy: null, note: null, coming: null };
  const hooks = { hangOnExec: false, restartOnExec: false, midiDelayMs: 0, checkOk: true, checkDelayMs: 0, checkProgress: { state: "idle" }, korg: null };
  const sim = new SimDevice({ channel: 9 });       // no image: answers the search, RAM reads come from `ram`
  const ram = new Map();                           // sparse device RAM for the screen state
  const streams = new Set();
  const display = new Uint8Array(1024);
  display[0] = 0x01;                               // top-left pixel lit
  display[127] = 0x80;                             // bottom row of page 0, right edge
  const send = (res, kind, data) => res.write(`event: ${kind}\ndata: ${JSON.stringify(data)}\n\n`);
  const server = createServer((req, res) => {
    const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type, X-Emu-Token", "Access-Control-Allow-Methods": "GET, POST" };
    if (req.method === "OPTIONS") { res.writeHead(204, cors); res.end(); return; }
    const url = new URL(req.url, "http://x");
    if ((url.searchParams.get("token") || req.headers["x-emu-token"]) !== TOKEN) { res.writeHead(401, cors); res.end("{}"); return; }
    if (url.pathname === "/events") {
      res.writeHead(200, { ...cors, "Content-Type": "text/event-stream" });
      streams.add(res);
      req.on("close", () => streams.delete(res));
      send(res, "status", { state: "empty" });
      return;
    }
    if (req.method === "GET" && url.pathname === "/check/progress") {
      res.writeHead(200, { ...cors, "Content-Type": "application/json" });
      res.end(JSON.stringify(hooks.checkProgress));
      return;
    }
    const chunks = [];
    req.on("data", c => chunks.push(c));
    req.on("end", () => {
      const body = Buffer.concat(chunks);
      if (url.pathname === "/firmware") { seen.firmware = body.length; seen.firmwareBody = body; }
      if (url.pathname === "/flash") seen.flash = body.length;
      if (url.pathname === "/midi") {
        seen.midi.push(body.toString("hex"));
        const reply = { 0x52: readRam, 0x53: writeAddress, 0x54: writeData, 0x57: exec }[body[6]]?.(body) ?? sim.handle(Array.from(body));
        if (reply) {
          const deliver = () => { for (const one of [reply, ...(sim.takeFollowUp?.() ?? [])]) for (const s of streams) send(s, "midi", Buffer.from(one).toString("hex")); };
          if (hooks.midiDelayMs) setTimeout(deliver, hooks.midiDelayMs);
          else deliver();
        }
      }
      let status = { state: "loaded" };
      if (url.pathname === "/check") {
        seen.check = { length: body.length, allow: url.searchParams.get("allow"), allowCode: url.searchParams.get("allowCode"), quick: url.searchParams.get("quick"), hardware: url.searchParams.get("hardware"), pair: body };
        status = { ok: hooks.checkOk, checks: [{ id: "boot:normal", ok: true, detail: "bootet bis zum Hauptbildschirm" }, { id: "kill_switch", ok: hooks.checkOk, detail: "Taste im RAM lesbar" }], changed: [] };
      }
      if (url.pathname.startsWith("/sd")) {
        if (req.method === "GET") seen.sd++;
        else seen.sdCalls.push(url.pathname);
        if (url.pathname === "/sd/system") { seen.system = body; card.inserted = true; }
        if (url.pathname === "/sd/insert") card.inserted = true;
        if (url.pathname === "/sd/eject") card.inserted = false;
        status = { available: true, inserted: card.inserted, folder: join(sdDir, "card"), korg: hooks.korg ?? "hacktribe", busy: false, running: false,
          size: hooks.cardSize ?? 1 << 30, cluster: 16384, copy: card.copy && { root: card.note.root, volume: card.note.volume } };
        const answer = cardFiles(url.pathname.slice(4), url.searchParams, body);
        if (Buffer.isBuffer(answer)) { res.writeHead(200, { ...cors, "Content-Type": "application/octet-stream" }); res.end(answer); return; }
        if (answer?.code) { res.writeHead(answer.code, { ...cors, "Content-Type": "application/json" }); res.end(JSON.stringify(answer)); return; }
        status = answer ?? status;
      }
      if (url.pathname === "/input") {
        seen.inputs.push(JSON.parse(body.toString()));
        status = { state: "running", device_ms: 1300, speed: 1 };
      }
      if (url.pathname === "/start") {
        seen.start = JSON.parse(body.toString() || "{}");
        status = { state: "running", device_ms: 1200, speed: 1 };
        if (hooks.holdBoot) status.booted = false;     // the main screen is not there yet; broadcast("status", { booted: true, ... }) ends it
        for (const s of streams) {
          send(s, "status", status);
          send(s, "display", Buffer.from(display).toString("base64"));
          send(s, "leds", { 35: 255, 45: 128 });       // SEQUENCER, blue LED of pad 1
        }
      }
      if (url.pathname === "/reset") { seen.reset = JSON.parse(body.toString()); status = { state: "running", device_ms: 10, speed: 1 }; }
      if (url.pathname === "/check/cancel") { seen.cancels = (seen.cancels ?? 0) + 1; endCheck?.(); }
      const finish = () => {
        res.writeHead(200, { ...cors, "Content-Type": "application/json" });
        res.end(JSON.stringify(status));
      };
      if (url.pathname === "/check" && hooks.checkDelayMs) {
        const timer = setTimeout(() => { endCheck = null; finish(); }, hooks.checkDelayMs);
        endCheck = () => { clearTimeout(timer); endCheck = null; status = { ok: false, cancelled: true, checks: [], changed: [] }; finish(); };
      }
      else finish();
    });
  });
  /** The routes for the files on the card and for the copy; undefined for the others. */
  function cardFiles(route, query, body) {
    const path = query.get("path") ?? "";
    const files = card.copy ?? card.own;
    const changing = ["file", "folder", "rename", "delete"].includes(route) && !(route === "file" && !body.length && !query.has("replace"));
    if (changing && hooks.cardBusy) return { code: 409, error: "Die Electribe schreibt gerade auf die Karte." };
    if (route === "files") return { entries: listFiles(files, path), free: 900 << 20, total: 1 << 30 };
    if (route === "file" && !changing) return files[path] ? Buffer.from(files[path]) : { code: 400, error: `${path} gibt es nicht.` };
    if (route === "file") files[path] = [...body];
    if (route === "folder") files[path] = null;
    if (route === "delete") delete files[path];
    if (route === "rename") { files[[...path.split("/").slice(0, -1), query.get("name")].join("/")] = files[path]; delete files[path]; }
    if (route === "copy/begin") card.coming = {};
    if (route === "copy/folder") card.coming[path] = null;
    if (route === "copy/file") card.coming[path] = [...body];
    if (route === "copy/use") { card.copy = card.coming; card.coming = null; card.note = { ...JSON.parse(body.toString()), was: { ...card.copy } }; }
    if (route === "copy/drop" && query.has("state") && query.get("state") !== JSON.stringify(card.copy)) return { code: 400, error: "In der Kopie hat sich noch etwas geändert." };
    if (route === "copy/drop") card.copy = card.coming = card.note = null;
    if (route !== "copy") return changing || route.startsWith("copy/") ? {} : undefined;
    if (!card.copy) return {};
    const { was, ...note } = card.note;
    const entries = (from, keep) => Object.keys(from).filter(keep).sort().map(p => ({ path: p, folder: from[p] === null }));
    return {
      ...note, state: JSON.stringify(card.copy), added: entries(card.copy, p => !(p in was)), deleted: entries(was, p => !(p in card.copy)),
      changed: entries(card.copy, p => p in was && String(was[p]) !== String(card.copy[p])),
    };
  }
  let endCheck = null;                  // answers the delayed check as a cancelled one
  function readRam(body) {
    const q = syxDec(Array.from(body.subarray(7, -1)));
    const addr = readU32le(q, 0);
    const bytes = Array.from({ length: readU32le(q, 4) }, (_, i) => ram.get(addr + i) ?? 0);
    return [0xf0, 0x42, 0x39, 0x00, 0x01, 0x24, 0x54, 0x52, 0x00, ...syxEnc(bytes), 0xf7];
  }
  let target = null;
  const ACK = [0xf0, 0x42, 0x39, 0x00, 0x01, 0x24, 0x21, 0xf7];
  function writeAddress(body) {
    const q = syxDec(Array.from(body.subarray(7, -1)));
    target = { addr: readU32le(q, 0), length: readU32le(q, 4) };
    return ACK;
  }
  function writeData(body) {
    poke(target.addr, syxDec(Array.from(body.subarray(7, -1))).slice(0, target.length));
    return ACK;
  }
  // Code is not run here; the address is noted, and the firmware can be made to hang afterwards.
  function exec(body) {
    seen.exec.push(readU32le(syxDec(Array.from(body.subarray(7, -1))), 0));
    if (hooks.hangOnExec) setTimeout(() => { for (const s of streams) send(s, "status", { state: "hung", error: "Die Firmware hängt." }); }, 100);
    // A restart shows as device time starting over.
    if (hooks.restartOnExec) setTimeout(() => { for (const s of streams) send(s, "status", { state: "running", device_ms: 10 }); }, 100);
    return ACK;
  }
  const poke = (addr, bytes) => bytes.forEach((b, i) => ram.set(addr + i, b));
  const word = (addr, v) => poke(addr, u32le(v));
  return new Promise(ok => server.listen(0, "127.0.0.1", () => ok({ server, seen, hooks, card, word, poke, ram, port: server.address().port, broadcast: (kind, data) => { for (const s of streams) send(s, kind, data); } })));
}

/** What lies directly in the folder `path` of `files`, as the service and the app list it. */
function listFiles(files, path) {
  const rows = new Map();
  for (const [at, bytes] of Object.entries(files)) {
    if (path && !at.startsWith(`${path}/`)) continue;
    const [name, ...more] = at.slice(path ? path.length + 1 : 0).split("/");
    rows.set(name, { name, folder: more.length > 0 || bytes === null, size: more.length || !bytes ? 0 : bytes.length, modified: 1766620800000 });
  }
  return [...rows.values()];
}

// A stand-in for tools/esx/emu/server.py, the ESX-1's service: its routes and events (status, display, leds, sd), no
// firmware. The display is the codes of its two lines (8 and 6) and the 64 bytes of the controller's own characters.
// Its answers time like the service's: an input is taken by the run thread, so the answer to POST /input carries the state
// from before it, and the switch-off reaches the page as a status event before that answer. Letting go of the power switch
// never fails; any other input while the ESX-1 is not running is a 400. How long a key is held for the OS (KEY_HOLD_NS)
// is the service's, tested in tools/esx/emu/test_server.py with the rest of the Python service. The Patcher's routes are
// there as on the Electribe 2's: POST /check (the original upload and the copy, one after the other; `hooks` decides the
// result, as `checkOk`, `checkDelayMs` and `checkProgress` do there) and POST /sd/system (the .BSS alone, into the root of
// the card, and the card in; `hooks.otherBss` names a .BSS that lies there already, which is a 400). `seen.posts` keeps
// the order of the POSTs.
export const ESX_TOKEN = "e2e-esx-token";

/** @param {string} origin the page origin allowed by CORS; @param {{smDir: string}} opts the folder reported for the card */
export function fakeEsxService(origin, { smDir = "" } = {}) {
  const seen = { firmware: 0, firmwareBody: null, start: null, inputs: [], sd: 0, sdCalls: [], check: null, system: null, posts: [] };
  const hooks = { checkOk: true, checkDelayMs: 0, checkProgress: { state: "idle" }, otherBss: null };
  const card = { inserted: false };
  const streams = new Set();
  // Line 1 "ESX TEST" with an own character (code 2, a full block) in its last cell; line 2 "A.01"; character 0 and 1
  // set the symbols PATTERN (byte 9, bit 4) and Drum 1's bar (byte 7, bit 0) and PLAY (byte 5, bit 1).
  const cgram = new Uint8Array(64);
  cgram[9] = 0x10;
  cgram[7] = 0x01;
  cgram[5] = 0x02;
  cgram.fill(0x1f, 16, 24);
  const codes = Uint8Array.from([..."ESX TES"].map(c => c.charCodeAt(0)).concat([2], [..."A.01  "].map(c => c.charCodeAt(0))));
  const display = Buffer.concat([Buffer.from(codes), Buffer.from(cgram)]).toString("base64");
  let state = { state: "empty", booted: false };
  const send = (res, kind, data) => res.write(`event: ${kind}\ndata: ${JSON.stringify(data)}\n\n`);
  const broadcast = (kind, data) => { for (const s of streams) send(s, kind, data); };
  const server = createServer((req, res) => {
    const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type, X-Emu-Token", "Access-Control-Allow-Methods": "GET, POST" };
    if (req.method === "OPTIONS") { res.writeHead(204, cors); res.end(); return; }
    const url = new URL(req.url, "http://x");
    if ((url.searchParams.get("token") || req.headers["x-emu-token"]) !== ESX_TOKEN) { res.writeHead(401, cors); res.end("{}"); return; }
    if (url.pathname === "/events") {
      res.writeHead(200, { ...cors, "Content-Type": "text/event-stream" });
      streams.add(res);
      req.on("close", () => streams.delete(res));
      send(res, "status", state);
      return;
    }
    if (req.method === "GET" && url.pathname === "/check/progress") {
      res.writeHead(200, { ...cors, "Content-Type": "application/json" });
      res.end(JSON.stringify(hooks.checkProgress));
      return;
    }
    const chunks = [];
    req.on("data", c => chunks.push(c));
    req.on("end", () => {
      const body = Buffer.concat(chunks);
      let answer = state;
      let code = 200;
      let delayMs = 0;
      if (req.method === "POST") seen.posts.push(url.pathname);
      if (url.pathname === "/stop") {
        state = { state: state.state === "empty" ? "empty" : "stopped", booted: false };
        answer = state;
        broadcast("status", state);
      }
      if (url.pathname === "/check") {
        const quick = url.searchParams.get("quick");
        seen.check = { length: body.length, allow: url.searchParams.get("allow"), allowCode: url.searchParams.get("allowCode"), quick, foreign: url.searchParams.get("foreign"), pair: body };
        answer = {
          ok: hooks.checkOk, changed: [],
          checks: [
            { id: "header", ok: true, detail: "der 32-Byte-Kopf der .BSS ist unverändert, ihre 32-Bit-Wörter ergeben 0" },
            { id: "boot:normal", ok: true, detail: "bootet bis zur Hauptschleife" },
            { id: "kill_switch", ok: hooks.checkOk, detail: "mit STOP/CANCEL gehalten normaler Start bis zur Hauptschleife" },
            ...(quick ? [{ id: "quick", ok: true, detail: "Kurzprüfung: Start und Rettungswege; die Tests der einzelnen Funktionen liefen nicht" }] : []),
          ],
        };
        delayMs = hooks.checkDelayMs;
      }
      if (url.pathname === "/firmware") {
        seen.firmware = body.length;
        seen.firmwareBody = body;
        state = { state: "loaded", booted: false };
        answer = state;
      }
      if (url.pathname === "/start") {
        seen.start = JSON.parse(body.toString() || "{}");
        state = { state: "running", booted: true, device_ms: 2300, speed: 1 };
        answer = state;
        broadcast("status", state);
        broadcast("display", display);
        broadcast("leds", { 8: 255, 45: 255, 42: 255 });   // PATTERN (1,0), PATTERN SET (5,5), green select 1 (5,2)
      }
      if (url.pathname === "/input") {
        const input = JSON.parse(body.toString());
        seen.inputs.push(input);
        if (input.kind === "power" && !input.down) answer = state;
        else if (state.state !== "running") { code = 400; answer = { error: "Die ESX-1 läuft nicht." }; }
        else if (input.kind === "power") {
          answer = state;
          state = { state: "off", booted: false };
          broadcast("status", state);
          broadcast("display", Buffer.concat([Buffer.alloc(14, 0x20), Buffer.from(cgram)]).toString("base64"));
          broadcast("leds", {});
          delayMs = 100;
        }
      }
      if (url.pathname.startsWith("/sd")) {
        if (req.method === "GET") seen.sd++;
        else seen.sdCalls.push(url.pathname);
        if (url.pathname === "/sd/insert") card.inserted = true;
        if (url.pathname === "/sd/eject") card.inserted = false;
        if (url.pathname === "/sd/system" && !hooks.otherBss) { seen.system = body; card.inserted = true; }
        answer = { available: true, inserted: card.inserted, folder: join(smDir, "card"), busy: false, running: state.state === "running", card: card.inserted ? { mib: 64 } : null };
        if (url.pathname === "/sd/system" && !hooks.otherBss) answer = { ...answer, file: "SYSTEM.BSS" };
        if (url.pathname === "/sd/system" && hooks.otherBss) { code = 400; answer = { error: `Im Hauptordner der Karte liegt schon ${hooks.otherBss}.` }; }
      }
      const finish = () => {
        res.writeHead(code, { ...cors, "Content-Type": "application/json" });
        res.end(JSON.stringify(answer));
      };
      if (delayMs) setTimeout(finish, delayMs);
      else finish();
    });
  });
  return new Promise(ok => server.listen(0, "127.0.0.1", () => ok({
    server, seen, hooks, port: server.address().port, broadcast, codes, cgram,
    /** Switched off and without firmware, as a service that has just started. */
    reset() { state = { state: "empty", booted: false }; seen.inputs.length = 0; seen.posts.length = 0; },
  })));
}
