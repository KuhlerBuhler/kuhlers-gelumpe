#!/usr/bin/env node
/**
 * Deletes the Actions caches of develop or main that a newer cache of the same family replaced, so the 10 GB limit
 * does not evict the newest ones. Only the Rust (Swatinem/rust-cache), sidecar and Android families
 * are touched.
 *
 *   node tools/ci/cache-prune.mjs [ref]      ref defaults to GITHUB_REF; needs GITHUB_TOKEN (actions: write)
 */
import { fileURLToPath } from "node:url";

const FAMILIES = [
  /^(v0-rust-.+)-[0-9a-f]{8}-[0-9a-f]{8}$/,
  /^(sidecar-[^-]+-[^-]+)-py[^-]+-[0-9a-f]{64}$/,
  /^(android-emulator|gradle-android)-[0-9a-f]{64}$/,
];
const REFS = new Set(["refs/heads/develop", "refs/heads/main"]);

/** The family of a cache key, or null when the key belongs to no family this script may prune. */
export function family(key) {
  for (const pattern of FAMILIES) {
    const match = pattern.exec(key);
    if (match) return match[1];
  }
  return null;
}

/** The caches to delete: in each family all but the newest. Caches are { id, key, ref, created_at }. */
export function stale(caches) {
  const newest = new Map();
  for (const cache of caches) {
    const name = family(cache.key);
    if (!name) continue;
    const group = `${cache.ref} ${name}`;
    const kept = newest.get(group);
    if (!kept || cache.created_at > kept.created_at) newest.set(group, cache);
  }
  return caches.filter(cache => {
    const name = family(cache.key);
    return name && newest.get(`${cache.ref} ${name}`) !== cache;
  });
}

async function api(path, method = "GET") {
  const response = await fetch(`https://api.github.com/repos/${process.env.GITHUB_REPOSITORY}${path}`, {
    method,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
      "X-GitHub-Api-Version": "2022-11-28",
    },
  });
  if (!response.ok && response.status !== 404) throw new Error(`${method} ${path}: ${response.status} ${await response.text()}`);
  return method === "GET" ? response.json() : null;
}

async function list(ref) {
  const caches = [];
  for (let page = 1; ; page++) {
    const { actions_caches } = await api(`/actions/caches?ref=${encodeURIComponent(ref)}&per_page=100&page=${page}`);
    caches.push(...actions_caches);
    if (actions_caches.length < 100) return caches;
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const ref = process.argv[2] ?? process.env.GITHUB_REF;
  if (!REFS.has(ref)) {
    console.log(`${ref}: caches are only pruned on develop and main`);
  } else {
    const caches = (await list(ref)).filter(cache => cache.ref === ref);
    const old = stale(caches);
    for (const cache of old) {
      await api(`/actions/caches/${cache.id}`, "DELETE");
      console.log(`deleted ${cache.key} (${Math.round(cache.size_in_bytes / 1048576)} MB, ${cache.created_at})`);
    }
    console.log(`${ref}: ${old.length} of ${caches.length} caches deleted`);
  }
}
