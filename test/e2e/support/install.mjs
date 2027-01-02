/**
 * Loaded into the page by the browser tests, before anyone clicks connect:
 * installs the simulated device as Web MIDI ports, with the same firmware
 * the test hands to the page, and optional failures from the URL query.
 * Never part of the published page.
 */
import { installWebMidiStub } from "/src/webmidi.mjs";
import { VsbImage } from "/src/image.mjs";
import { hardwareOf } from "/src/firmware.mjs";
import { FLASH } from "/src/layout.mjs";
import { FLASH_END } from "/src/protocol.mjs";
import { SimCard } from "/src/card-sim.mjs";
import { remoteRuntime } from "./remote-runtime.mjs";

const q = new URLSearchParams(location.search);
const list = name => (q.get(name) || "").split(",").filter(Boolean).map(Number);

// ?vsb=name: the device runs another file of the scratch directory than system.vsb.
const bytes = new Uint8Array(await (await fetch(`/test-support/files/${q.get("vsb") || "system.vsb"}`)).arrayBuffer());
// ?noram: a sampler that answers the search and nothing else, so the page cannot read its display.
// ?card: BLECH's own commands and a card the test fills (window.__ceeCard, a Map of file name to bytes: e2sSample.all, e2sSample.tmp, SYSTEM.VSB).
const card = q.has("card") || q.has("cardfiles") ? new Map() : null;
window.__ceeCard = card;
// ?cardfiles: the command for the whole card as well, its folders and files in window.__ceeFiles (src/card-sim.mjs), empty until the test fills them.
const cardFiles = q.has("cardfiles") ? new SimCard() : null;
window.__ceeFiles = cardFiles;
// The flash as a device with this firmware has it: erased, with the user-data mark of its colour that session.hardware() reads.
const flash = new Uint8Array(FLASH_END).fill(0xff);
flash.set(new TextEncoder().encode(hardwareOf(bytes) === "blue" ? "KORGelec2USR" : "KORGele2sUSR"), FLASH.userDataStart);
// ?remote: BLECH's own commands and the runtime's remote (remote-runtime.mjs); what reaches the firmware is in window.__ceeRemote.
// ?blue: the search is answered as Korg's firmware of the blue does, model 0x23.
const sim = installWebMidiStub({ model: q.has("blue") ? 0x23 : undefined, image: q.has("noram") ? null : new VsbImage(bytes), hacktribe: !q.has("noram"), channel: 9, latencyMs: Number(q.get("latency") ?? 2), blech: q.has("card") || q.has("cardfiles") || q.has("remote"), card, cardFiles, flash });
if (q.has("remote")) {
  const runtime = remoteRuntime();
  window.__ceeRemote = runtime.got;
  sim.device.execute = addr => runtime.execute(addr, sim.device);
}

// ?exec=1: the stand-in takes an execute command and notes the address, which it never does otherwise.
if (q.has("exec")) sim.device.execute = addr => { (window.__ceeExec ??= []).push(addr); return true; };

const swallow = list("swallow");
const corrupt = list("corrupt");
const unplugAfter = q.has("unplugAfter") ? Number(q.get("unplugAfter")) : null;
if (swallow.length || corrupt.length || unplugAfter !== null) {
  const input = sim.access.inputs.get("sim-in");
  const output = sim.access.outputs.get("sim-out");
  // The page also polls the device (screen state, display), so the counts start only when a test arms them, just before its send.
  let armed = false;
  let replies = 0;
  let sent = 0;
  window.__ceeArm = () => { armed = true; replies = 0; sent = 0; };
  const realSend = output.send;
  output.send = msg => {
    if (armed) sent++;
    if (armed && unplugAfter !== null && sent > unplugAfter) {
      output.state = "disconnected";
      sim.access.onstatechange?.({ port: output });
      return;
    }
    realSend(msg);
  };
  // The page sets onmidimessage later; wrap whatever it sets.
  let handler = null;
  Object.defineProperty(input, "onmidimessage", {
    set(fn) { handler = fn; },
    get() {
      return e => {
        if (armed) replies++;
        if (armed && swallow.includes(replies)) return;
        let data = e.data;
        if (armed && corrupt.includes(replies) && (data[6] === 0x54 || data[6] === 0x40)) { data = Uint8Array.from(data); data[data.length - 2] ^= 1; }
        handler?.({ data });
      };
    },
  });
}
window.__ceeSim = sim;
