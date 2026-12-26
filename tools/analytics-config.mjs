import { analyticsReady, BUNDLED_PRIVACY_URL } from "../src/analytics-config.mjs";

export function analyticsBuildConfig(env = {}, appVersion = "development") {
  const betaFlag = env.GELUMPE_ANALYTICS_BETA_ENABLED;
  const betaEnabled = betaFlag === "true" && /^\d+\.\d+\.\d+-beta\.\d+$/.test(appVersion);
  const flag = betaFlag === undefined ? env.GELUMPE_ANALYTICS_ENABLED : String(betaEnabled);
  const fields = ["PROJECT_KEY", "PRIVACY_URL", "POLICY_VERSION", "GEOIP_READY"];
  const disabled = { enabled: false, projectKey: "", privacyUrl: "", policyVersion: "", geoipReady: false, appVersion };
  if (flag === "false" || (!flag && !fields.some(name => env[`GELUMPE_ANALYTICS_${name}`]))) return disabled;
  const config = { enabled: flag === "true", projectKey: env.GELUMPE_ANALYTICS_PROJECT_KEY ?? "", privacyUrl: env.GELUMPE_ANALYTICS_PRIVACY_URL || (betaEnabled ? BUNDLED_PRIVACY_URL : ""), policyVersion: env.GELUMPE_ANALYTICS_POLICY_VERSION ?? "", geoipReady: env.GELUMPE_ANALYTICS_GEOIP_READY === "true", appVersion };
  if (!analyticsReady(config)) throw new Error("analytics activation requires a public project token, HTTPS or bundled privacy notice, policy version and verified country-only GeoIP settings");
  return config;
}
