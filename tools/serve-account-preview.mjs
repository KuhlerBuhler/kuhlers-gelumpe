#!/usr/bin/env node
import { createServer, request as httpRequest } from "node:http";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { PROFILE_BODY_LIMIT, PROFILE_ID, validProfileDraft } from "../src/account-profile.mjs";
import { startServer } from "./serve.mjs";

const API_BASE = "https://morgenschiss.de/api/blechtribe";
const WEB_ORIGIN = "https://gelumpe.morgenschiss.de";
const API_PATH = "/api/blechtribe";
const COOKIE = "__Host-blechtribe_session";
const OPAQUE = /^[a-f0-9]{64}$/;
const METHODS = new Map([["/auth/start", "POST"], ["/auth/poll", "POST"], ["/auth/cancel", "POST"], ["/session", "GET"], ["/logout", "POST"], ["/account", "DELETE"]]);

class PreviewError extends Error {
  constructor(status) { super("account_preview_error"); this.status = status; }
}
function reply(res, status, body = { error: "unavailable" }) {
  res.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff" });
  res.end(JSON.stringify(body));
}
function sessionCookie(header = "") {
  const matches = String(header).split(";").map(part => part.trim()).filter(part => part.startsWith(`${COOKIE}=`));
  if (matches.length > 1 || matches.length === 1 && !OPAQUE.test(matches[0].slice(COOKIE.length + 1))) throw new PreviewError(400);
  return matches[0] ?? null;
}
function responseCookies(headers) {
  return headers.getSetCookie().filter(value => value.startsWith(`${COOKIE}=`)).map(value => {
    const [pair] = value.split(";");
    const token = pair.slice(COOKIE.length + 1);
    if (token && !OPAQUE.test(token) || /;\s*Domain\s*=/i.test(value)
      || !/;\s*Path=\/(?:;|$)/i.test(value) || !/;\s*HttpOnly(?:;|$)/i.test(value)
      || !/;\s*Secure(?:;|$)/i.test(value) || !/;\s*SameSite=Lax(?:;|$)/i.test(value)) throw new PreviewError(502);
    return value;
  });
}
async function readRequest(req, path) {
  const limit = path === "/profile" ? PROFILE_BODY_LIMIT : 4096;
  const length = req.headers["content-length"];
  if (length !== undefined && (!/^\d+$/.test(length) || Number(length) > limit)) throw new PreviewError(413);
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) throw new PreviewError(413);
    chunks.push(chunk);
  }
  const text = Buffer.concat(chunks).toString("utf8");
  if (req.method === "GET" || path === "/logout" || path === "/account") {
    if (text.trim()) throw new PreviewError(400);
    return undefined;
  }
  let body;
  try { body = JSON.parse(text); } catch { throw new PreviewError(400); }
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new PreviewError(400);
  const keys = Object.keys(body);
  if (path === "/profile") {
    if (!validProfileDraft(body)) throw new PreviewError(400);
  } else if (path === "/auth/start") {
    if (keys.length !== 1 || keys[0] !== "mode" || body.mode !== "cookie") throw new PreviewError(400);
  } else if (keys.length !== 2 || !keys.every(key => key === "request_id" || key === "poll_secret") || typeof body.request_id !== "string" || typeof body.poll_secret !== "string" || !OPAQUE.test(body.request_id) || !OPAQUE.test(body.poll_secret)) throw new PreviewError(400);
  return JSON.stringify(body);
}
async function readResponse(response) {
  const chunks = [];
  let size = 0;
  if (response.body) for await (const chunk of response.body) {
    size += chunk.length;
    if (size > 65536) throw new PreviewError(502);
    chunks.push(chunk);
  }
  const data = Buffer.concat(chunks).toString("utf8");
  if (response.status !== 204) {
    let body;
    try { body = JSON.parse(data); } catch { throw new PreviewError(502); }
    if (!body || typeof body !== "object" || Array.isArray(body) || Object.hasOwn(body, "token")) throw new PreviewError(502);
  }
  return data;
}
async function relay(req, res, path, send) {
  const visitor = path.startsWith("/profiles/") && PROFILE_ID.test(path.slice("/profiles/".length));
  const methods = visitor ? ["GET"] : path === "/profile" ? ["GET", "POST"] : METHODS.has(path) ? [METHODS.get(path)] : [];
  if (!methods.length) throw new PreviewError(404);
  if (!methods.includes(req.method)) throw new PreviewError(405);
  if (req.headers.authorization !== undefined) throw new PreviewError(403);
  const cookie = visitor ? null : sessionCookie(req.headers.cookie);
  const body = await readRequest(req, path);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  timer.unref?.();
  const abort = () => controller.abort();
  req.once("aborted", abort);
  res.once("close", abort);
  try {
    const headers = { Accept: "application/json", Origin: WEB_ORIGIN };
    if (cookie) headers.Cookie = cookie;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const response = await send(`${API_BASE}${path}`, { method: req.method, headers, body, credentials: "omit", redirect: "error", referrerPolicy: "no-referrer", signal: controller.signal });
    const data = await readResponse(response);
    const cookies = visitor ? [] : responseCookies(response.headers);
    const output = { "Content-Type": "application/json", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff" };
    if (cookies.length) output["Set-Cookie"] = cookies;
    res.writeHead(response.status, output);
    res.end(data);
  } finally { clearTimeout(timer); req.off("aborted", abort); res.off("close", abort); }
}
function staticRequest(req, res, port) {
  const upstream = httpRequest({ hostname: "127.0.0.1", port, method: req.method, path: req.url, headers: { Host: `127.0.0.1:${port}` }, timeout: 8000 }, response => {
    res.writeHead(response.statusCode, response.headers);
    response.pipe(res);
  });
  upstream.on("timeout", () => upstream.destroy());
  upstream.on("error", () => { if (!res.headersSent) reply(res, 503); else res.destroy(); });
  res.once("close", () => upstream.destroy());
  upstream.end();
}

export async function startAccountPreview(port = 8738, { fetch: send = globalThis.fetch } = {}) {
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new TypeError("Invalid preview port");
  const staticServer = await startServer(0, { host: "127.0.0.1", publicOrigin: "" });
  const server = createServer({ headersTimeout: 10_000, requestTimeout: 10_000 }, async (req, res) => {
    try {
      const host = `localhost:${server.address().port}`, ownOrigin = `http://${host}`;
      if (req.headers.host !== host || req.headers.origin !== undefined && req.headers.origin !== ownOrigin) throw new PreviewError(403);
      if (!req.url.startsWith("/") || req.url.startsWith("//")) throw new PreviewError(400);
      const url = new URL(req.url, ownOrigin);
      if (url.pathname === API_PATH || url.pathname.startsWith(`${API_PATH}/`)) {
        if (url.search) throw new PreviewError(404);
        if (req.method !== "GET" && req.headers.origin !== ownOrigin) throw new PreviewError(403);
        await relay(req, res, url.pathname.slice(API_PATH.length), send);
        return;
      }
      if (req.method !== "GET" && req.method !== "HEAD") throw new PreviewError(405);
      if (url.pathname === "/app/account-config.mjs") {
        res.writeHead(200, { "Content-Type": "text/javascript", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff" });
        res.end(`export const ACCOUNT_CONFIG = Object.freeze(${JSON.stringify({ enabled: true, apiBase: API_BASE, requestBase: API_PATH })});\n`);
        return;
      }
      staticRequest(req, res, staticServer.address().port);
    } catch (error) {
      req.resume();
      if (!res.headersSent) reply(res, error instanceof PreviewError ? error.status : 503);
      else res.destroy();
    }
  });
  server.once("close", () => staticServer.close());
  try {
    await new Promise((ok, fail) => { server.once("error", fail); server.listen(port, "127.0.0.1", () => { server.off("error", fail); ok(); }); });
  } catch (error) { staticServer.close(); throw error; }
  return server;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  startAccountPreview(Number(process.argv[2] ?? 8738)).then(server => console.log(`http://localhost:${server.address().port}/#account`)).catch(() => { console.error("Kontovorschau konnte nicht gestartet werden."); process.exitCode = 1; });
}
