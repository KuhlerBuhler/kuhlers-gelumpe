/**
 * Where this page reaches the emulator service. Normally the service runs on this computer at
 * http://127.0.0.1:<port>. Behind a reverse proxy the page server hands the service through its
 * own path instead (tools/serve.mjs, GELUMPE_PUBLIC_ORIGIN), so browser and service share one
 * origin: that works over HTTPS, and the visitor's 127.0.0.1 is their own machine, not the server.
 * The ESX-1 has a service of its own; its link is the `esx` part of the Electribe 2's (`#emu=…&esx=…`).
 */

/**
 * The path of the service below this page's own origin, or null for one that points elsewhere.
 * A link is a stranger's text, so `//evil.example/x` and `/\evil.example/x` must not become
 * another host: that would send the key and the firmware there.
 */
export function emuOwnPath(path, origin = location.origin) {
  if (typeof path !== "string" || !path.startsWith("/")) return null;
  let url;
  try {
    url = new URL(path, origin);
  } catch {
    return null;
  }
  if (url.origin !== origin) return null;
  return url.pathname.replace(/\/+$/, "") || "/";
}

/** One part of a link, `name=port:key` or `name=/path:key`; null when there is none or it leads elsewhere. */
function linkPart(hash, name, origin) {
  const m = String(hash).match(new RegExp(String.raw`(?:^#|&)${name}=([\w./-]+):([\w-]+)`));
  if (!m) return null;
  if (/^\d+$/.test(m[1])) return { port: Number(m[1]), token: m[2] };
  const path = emuOwnPath(m[1], origin);
  return path ? { path, token: m[2] } : null;
}

/**
 * A link from `#emu=port:key`, or `#emu=/path:key` behind a reverse proxy, with the ESX-1's service as its `esx` part
 * when the hash has `esx=…` too; null for one that leads elsewhere.
 */
export function parseEmuLink(hash, origin = location.origin) {
  const e2 = linkPart(hash, "emu", origin);
  const esx = linkPart(hash, "esx", origin);
  if (!e2 && !esx) return null;
  return esx ? { ...(e2 ?? {}), esx } : e2;
}

/** The base address of the service for a link from /emu.json or `#emu=…`; empty when it leads elsewhere or nowhere. */
export function emuBase(link) {
  if (!link) return "";
  if (link.path) {
    const path = emuOwnPath(link.path);
    return path ? new URL(path, location.origin).href : "";
  }
  return Number.isInteger(link.port) ? `http://127.0.0.1:${link.port}` : "";
}

/** The link as `#emu=…` carries it over to the emulator's own window: its path when proxied, else its port. */
export function emuHash(link) {
  return `${link.path || link.port}:${link.token}`;
}

/** The log in ~/.gelumpe where the desktop app keeps what its service of `which` device says (src-tauri/src/desktop.rs). */
export const appLog = which => `${which === "esx" ? "esx-" : ""}emu.log`;

/** The whole link as a hash for the emulator's own window: `emu=…`, and `esx=…` for the ESX-1's service. */
export function emuFragment(link) {
  if (!link) return "";
  return [emuBase(link) ? `emu=${emuHash(link)}` : "", link.esx && emuBase(link.esx) ? `esx=${emuHash(link.esx)}` : ""].filter(Boolean).join("&");
}

/**
 * The emulator service of the Android app (src-tauri/src/emulator.rs), or null elsewhere. `start` gives its link and starts
 * it when needed; `ended` says why it no longer answers: "stopped", "memory", "crashed", or "running" when it does.
 * `card` shows the SD card in the phone's file manager, `log` offers the service's log to other apps.
 */
export function phoneEmulator(scope = globalThis) {
  const invoke = scope.__GELUMPE_MOBILE ? scope.__TAURI__?.core?.invoke : null;
  return invoke ? { start: () => invoke("emulator_start"), ended: () => invoke("emulator_ended"), card: () => invoke("emulator_card"), log: () => invoke("emulator_log") } : null;
}
