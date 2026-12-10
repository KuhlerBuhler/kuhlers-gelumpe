export function accountReady(config = {}) {
  if (config.enabled !== true || typeof config.apiBase !== "string") return false;
  try {
    const url = new URL(config.apiBase);
    return url.protocol === "https:" && !url.username && !url.password && !url.search && !url.hash
      && url.pathname === "/api/blechtribe" && url.toString() === config.apiBase;
  } catch { return false; }
}

export function accountConfigFromEnv(env = {}) {
  return { enabled: env.GELUMPE_ACCOUNT_ENABLED === "true", apiBase: env.GELUMPE_ACCOUNT_API_BASE ?? "https://morgenschiss.de/api/blechtribe" };
}
