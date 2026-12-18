export function accountReady(config = {}) {
  if (config.enabled !== true || typeof config.apiBase !== "string") return false;
  try {
    const url = new URL(config.apiBase);
    return url.protocol === "https:" && !url.username && !url.password && !url.search && !url.hash
      && url.pathname === "/api/blechtribe" && url.toString() === config.apiBase;
  } catch { return false; }
}

export function accountConfigFromEnv(env = {}, version = "") {
  const enabled = env.GELUMPE_ACCOUNT_ENABLED === undefined
    ? /^\d+\.\d+\.\d+-beta\.\d+$/.test(version) : env.GELUMPE_ACCOUNT_ENABLED === "true";
  return { enabled, apiBase: env.GELUMPE_ACCOUNT_API_BASE ?? "https://morgenschiss.de/api/blechtribe" };
}
