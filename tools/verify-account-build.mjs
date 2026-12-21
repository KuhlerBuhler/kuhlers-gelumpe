import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { accountConfigFromEnv, accountReady } from "../src/account-config.mjs";

export function verifyAccountBuild(config, env = {}, version = "") {
  const expected = accountConfigFromEnv(env, version);
  if (config?.enabled !== expected.enabled || config.apiBase !== expected.apiBase
    || expected.enabled && !accountReady(config)) throw new Error("Account build configuration does not match the requested settings");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { ACCOUNT_CONFIG } = await import("../dist/app/account-config.mjs");
  const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  verifyAccountBuild(ACCOUNT_CONFIG, process.env, version);
  console.log(`Account login: ${ACCOUNT_CONFIG.enabled ? "enabled" : "disabled"}`);
}
