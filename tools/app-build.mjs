#!/usr/bin/env node
// npm run app:build. The Tauri CLI stops when tauri.conf.json asks for updater files and the signing key is missing.
import { spawnSync } from "node:child_process";
import { pathToFileURL } from "node:url";

/** The cargo arguments for `args` under `env`. */
export function appBuildArgs(args, env) {
  if (env.TAURI_SIGNING_PRIVATE_KEY) return ["tauri", "build", ...args];
  return ["tauri", "build", ...args, "--config", JSON.stringify({ bundle: { createUpdaterArtifacts: false } })];
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const cargoArgs = appBuildArgs(process.argv.slice(2), process.env);
  if (!process.env.TAURI_SIGNING_PRIVATE_KEY) console.error("TAURI_SIGNING_PRIVATE_KEY ist nicht gesetzt: gebaut wird ohne Update-Dateien (.sig, .app.tar.gz).");
  const result = spawnSync("cargo", cargoArgs, { stdio: "inherit" });
  process.exit(result.status ?? 1);
}
