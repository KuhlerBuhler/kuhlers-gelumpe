import { existsSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { analyticsBuildConfig } from "./analytics-config.mjs";
import { BUNDLED_PRIVACY_URL } from "../src/analytics-config.mjs";

export function verifyAnalyticsBuild(config, env, version, bundledNoticeExists) {
  const expected = analyticsBuildConfig(env, version);
  if (Object.keys(expected).some(key => config?.[key] !== expected[key])) {
    throw new Error("Analytics build configuration does not match the requested settings");
  }
  if (expected.enabled && expected.privacyUrl === BUNDLED_PRIVACY_URL && !bundledNoticeExists) {
    throw new Error("Bundled analytics privacy notice is missing");
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { ANALYTICS_CONFIG } = await import("../dist/app/analytics-config.mjs");
  const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  verifyAnalyticsBuild(ANALYTICS_CONFIG, process.env, version, existsSync(new URL("../dist/analytics-privacy.html", import.meta.url)));
  console.log(`Analytics: ${ANALYTICS_CONFIG.enabled ? "enabled" : "disabled"}`);
}
