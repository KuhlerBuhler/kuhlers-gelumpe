#!/usr/bin/env node
/**
 * Start the editor page and the emulator services together.
 *
 *   npm start
 *
 * The page runs on 127.0.0.1:8737 (PORT), the emulator on 8740 (EMU_PORT), the ESX-1's emulator on 8741
 * (ESX_EMU_PORT). The page finds both by itself through /emu.json; Ctrl+C stops all of them.
 * An emulator that ends by itself is started again on the same port, and the page reconnects.
 *
 * A stop signal ends everything for good: no emulator is started after it, and one that does not leave by
 * itself is killed (EMULATOR_END_MS), so a process that stops this way - `docker compose down` stops
 * the container that runs this script - leaves no emulator behind.
 */
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import { startServer } from "./serve.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";

const port = Number(process.env.PORT || 8737);
const emuPort = Number(process.env.EMU_PORT || 8740);
const esxPort = Number(process.env.ESX_EMU_PORT || 8741);
const host = process.env.GELUMPE_HOST || "127.0.0.1";
// The emulators save card, flash and NAND on SIGTERM and give up on their own after 10 s
// (tools/emu/http_service.py); past that they are killed, so nothing waits for a service that does not leave.
const EMULATOR_END_MS = 15_000;

const token = randomBytes(16).toString("base64url");
const esxToken = randomBytes(16).toString("base64url");
// The page loads the BLECH set, which lists the runtime patches: they are built, not committed.
ensureRuntimePatches({ log: message => console.log(message) });
const server = await startServer(port, { host, emu: { port: emuPort, token, esx: { port: esxPort, token: esxToken } } });
console.log(`Editor läuft auf http://127.0.0.1:${port}/ (verbindet sich selbst mit dem Emulator)`);
let stopping = false;

/** Ends this process; the emulators are gone by now, or their time to save is up. */
function leave(code) {
  server.close();
  process.exit(code);
}

/**
 * One emulator service with its watchdog: `args` for tools/emu/start.mjs, `servicePort` its port, `env` its token. `name` starts the
 * line that says it ended. `proc` is the service as it runs, null while it is being started again.
 */
function service(name, args, servicePort, env) {
  const it = { proc: null, restart: null, pause: 500 };
  it.start = () => {
    it.restart = null;
    const started = Date.now();
    it.proc = spawn(process.execPath, [
      fileURLToPath(new URL("./emu/start.mjs", import.meta.url)),
      ...args, "--port", String(servicePort), "--page", `http://127.0.0.1:${port}`,
    ], { stdio: "inherit", env: { ...process.env, ...env, GELUMPE_PARENT_PID: String(process.pid) } });
    it.proc.on("exit", (code, signal) => {
      it.proc = null;
      if (stopping) {
        if (services.every(s => !s.proc)) leave(code ?? 0);
        return;
      }
      // Ran for a minute: the next failure starts quickly again. Failing at once: wait longer each time, up to 30 s.
      it.pause = Date.now() - started > 60_000 ? 1000 : Math.min(it.pause * 2, 30_000);
      console.error(`${name} ist beendet (${signal ?? code}). Neustart in ${it.pause / 1000} s.`);
      it.restart = setTimeout(it.start, it.pause);
    });
  };
  return it;
}

const services = [
  service("Der Emulator", [], emuPort, { E2_EMU_TOKEN: token }),
  service("Der Emulator der ESX-1", ["--esx"], esxPort, { ESX_EMU_TOKEN: esxToken }),
];

/** The stop signal: each emulator is asked to leave - it saves what it holds - and is not started again. */
function stop(signal) {
  if (stopping) {
    for (const s of services) s.proc?.kill("SIGKILL");      // a second Ctrl+C does not wait for the save
    leave(1);
    return;
  }
  stopping = true;
  for (const s of services) {
    clearTimeout(s.restart);
    s.restart = null;
  }
  if (services.every(s => !s.proc)) {
    leave(0);                  // nothing runs, and nothing is started again
    return;
  }
  for (const s of services) s.proc?.kill(signal);
  // Only reached when an emulator is still there after its own 10 s; then it is killed and this ends.
  setTimeout(() => {
    for (const s of services) s.proc?.kill("SIGKILL");
    leave(1);
  }, EMULATOR_END_MS).unref();
}

for (const s of services) s.start();
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(signal, () => stop(signal));
process.on("exit", () => { for (const s of services) s.proc?.kill(); });
