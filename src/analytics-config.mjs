export function analyticsReady(config) {
  try {
    const url = new URL(config.privacyUrl);
    return config.enabled === true && config.geoipReady === true && /^phc_[A-Za-z0-9_-]+$/.test(config.projectKey)
      && typeof config.policyVersion === "string" && /^[A-Za-z0-9._-]{1,80}$/.test(config.policyVersion)
      && url.protocol === "https:" && !url.username && !url.password
      && (!config.host || config.host === "https://eu.i.posthog.com");
  } catch { return false; }
}
