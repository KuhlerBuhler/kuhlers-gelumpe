#!/usr/bin/env node
/**
 * Start the local emulator service for the editor page.
 *
 *   npm run emu [-- --port 8740 --page http://127.0.0.1:8737]
 *   npm run emu:esx [-- --port 8741]      the ESX-1's service, tools/esx/emu/server.py
 *
 * Uses E2_EMU_PYTHON, else the venv in tools/emu/.venv, else python3. The
 * service prints the link that opens the editor already connected. It stops
 * with this script and with the script that started this one (GELUMPE_PARENT_PID,
 * set by tools/start.mjs), also when either is killed. tools/esx stays Python and C:
 * its service is started from here, by its path.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = new URL("./", import.meta.url);
const esx = process.argv.includes("--esx");
const server = fileURLToPath(new URL(esx ? "../esx/emu/server.py" : "server.py", here));
const venv = fileURLToPath(new URL(process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python", here));
const python = process.env.E2_EMU_PYTHON || (existsSync(venv) ? venv : "python3");
const parents = [process.pid, process.env.GELUMPE_PARENT_PID].filter(Boolean).flatMap(pid => ["--parent-pid", String(pid)]);
const args = process.argv.slice(2).filter(arg => arg !== "--esx");
const child = spawn(python, [server, ...parents, ...args], { stdio: "inherit" });
child.on("error", e => {
  console.error(`Python nicht gefunden (${python}): ${e.message}. Siehe tools/emu/README.md.`);
  process.exit(1);
});
child.on("exit", code => process.exit(code ?? 0));
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(signal, () => child.kill(signal));
process.on("exit", () => child.kill());
