/**
 * The ESX-1's service (tools/esx/emu/server.py) with a client, as test/esx-emulator-service.test.mjs and
 * test/esx-emulator-update.test.mjs drive it: requests with the token, the status and the display from the event
 * stream, waits in device time. For local tests only: it needs the user's own firmware and tools/emu/.venv.
 */
import assert from "node:assert/strict";
import { startService } from "./emu.mjs";
import { tempDir } from "./lifetime.mjs";

const ORIGIN = "http://127.0.0.1:8737";
const poll = ms => new Promise(r => setTimeout(r, ms));

/** The service of the ESX-1 in temporary folders (its SmartMedia folder, its NAND in there, the boot cache), with a client. */
export async function startEsx(env = {}) {
  const service = await startService({ device: "esx", env: { GELUMPE_CACHE_DIR: tempDir("esx-cache-"), ...env } });
  const base = `http://127.0.0.1:${service.port}`;
  const headers = { "X-Emu-Token": service.token, Origin: ORIGIN };
  const request = async (method, path, body) => {
    const res = await fetch(base + path, { method, body, headers, signal: AbortSignal.timeout(60_000) });
    return { status: res.status, body: await res.json() };
  };
  const status = { device_ms: 0, state: "empty", booted: false };
  const seen = { displays: [], leds: [], booted_ms: null, starting: false };
  const events = new AbortController();
  const stream = await fetch(`${base}/events?token=${service.token}`, { headers: { Origin: ORIGIN }, signal: events.signal });
  (async () => {
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for await (const chunk of stream.body) {
        buffer += decoder.decode(chunk, { stream: true });
        let end;
        while ((end = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const kind = block.match(/^event: (.*)$/m)?.[1];
          const data = block.match(/^data: (.*)$/m)?.[1];
          if (kind === "status") {
            Object.assign(status, JSON.parse(data));
            // A start is running and not booted, then booted: the device time of that, from this start and no earlier one.
            if (status.state === "running" && !status.booted) seen.starting = true;
            if (status.state === "running" && status.booted && seen.starting) [seen.booted_ms, seen.starting] = [status.device_ms, false];
          }
          if (kind === "display") seen.displays.push(Buffer.from(JSON.parse(data), "base64"));
          if (kind === "leds") seen.leds.push(JSON.parse(data));
        }
      }
    } catch {}
  })();
  /** The two lines of the last display event, as text. */
  const lines = () => {
    const d = seen.displays.at(-1);
    return d ? [d.subarray(0, 8).toString("latin1"), d.subarray(8, 14).toString("latin1")] : null;
  };
  return {
    ...service, request, status, seen, lines,
    async until(what, check, ms = 120_000) {
      for (const end = Date.now() + ms; !check(); await poll(5)) {
        if (status.state === "crashed") throw new Error(status.error);
        if (Date.now() > end) assert.fail(`timed out waiting for ${what}; the display shows ${JSON.stringify(lines())}`);
      }
    },
    /** `ms` of device time, as long as the ESX-1 runs. */
    async settle(ms) {
      const until = status.device_ms + ms;
      await this.until(`${ms} ms of device time`, () => status.device_ms >= until);
    },
    async press(row, column) {
      assert.equal((await request("POST", "/input", JSON.stringify({ kind: "button", row, column, down: true }))).status, 200);
      await this.settle(100);
      assert.equal((await request("POST", "/input", JSON.stringify({ kind: "button", row, column, down: false }))).status, 200);
      await this.settle(300);
    },
    async boot() {
      [seen.booted_ms, seen.starting] = [null, false];
      assert.equal((await request("POST", "/start", "{}")).status, 200);
      await this.until("the main loop", () => seen.booted_ms !== null);
    },
    async close() {
      events.abort();
      await service.stop();
    },
  };
}
