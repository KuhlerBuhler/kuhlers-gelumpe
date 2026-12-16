#!/usr/bin/env node
/**
 * Post a GitHub release to the Discord webhook (.github/workflows/discord-release.yml).
 *
 *   DISCORD_WEBHOOK=<url> node tools/discord-release.mjs <release.json> [--image code-space.png]
 *
 * A prerelease (the beta, tools/beta-release.mjs, posted by .github/workflows/beta.yml) goes to the webhook in
 * DISCORD_BETA_WEBHOOK instead: "Beta <version>" with the notes and the link, no @everyone, no mention at all,
 * as "Blechy" with assets/blechy/avatar.png (the head from head.png, scaled up without smoothing).
 * Without the webhook of its kind nothing is posted. A beta carries --image (tools/code-space-map.mjs) in its last embed.
 *
 * release.json is the release as GitHub's API gives it (tag_name, html_url, body). The notes go
 * out as embeds of at most 4000 characters, one message each, cut at line ends; the English part
 * (under "## English") starts a message of its own, after the German one; a last message with
 * only the link to the release follows, so it is one click away. The first message pings @everyone; the notes
 * themselves never ping, mentions in an embed do not notify.
 */
import { existsSync, readFileSync } from "node:fs";
import { basename } from "node:path";
import { fileURLToPath } from "node:url";
import { ENGLISH_HEADING, parseNotes } from "./release-lib.mjs";

/** Discord allows 4096 characters in an embed's description; the rest is margin. */
export const PART = 4000;

/** The notes in parts of at most `max` characters, cut at line ends; a longer line is cut where it must. */
export function split(text, max = PART) {
  const parts = [];
  let part = "";
  for (let line of String(text ?? "").replace(/\r\n/g, "\n").trim().split("\n")) {
    while (line.length > max) {
      if (part) { parts.push(part); part = ""; }
      parts.push(line.slice(0, max));
      line = line.slice(max);
    }
    const next = part ? `${part}\n${line}` : line;
    if (next.length > max) { parts.push(part); part = line; }
    else part = next;
  }
  if (part.trim()) parts.push(part);
  return parts;
}

/** The release body in parts: the German text first, then the English text under its heading, which starts a new part. */
export function splitBody(body, max = PART) {
  const { de, en } = parseNotes(body);
  return [...split(de, max), ...(en === null ? [] : split(`${ENGLISH_HEADING}\n\n${en}`, max))];
}

/** Name and picture every beta post shows, whatever the webhook in Discord is set to. */
export const BETA_AUTHOR = {
  username: "Blechy",
  avatar_url: "https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/assets/blechy/avatar.png",
};

/** The messages for a beta: the title with the link and the notes, posted as Blechy, nothing pings. An image goes into the last embed. */
export function betaMessages(release, image) {
  const version = String(release.name || release.tag_name).replace(/^v/, "");
  const parts = splitBody(release.body);
  if (!parts.length) parts.push("");
  return parts.map((description, i) => ({
    ...BETA_AUTHOR,
    allowed_mentions: { parse: [] },
    embeds: [{
      ...(i === 0 ? { title: `Beta ${version}`, url: release.html_url } : {}),
      description,
      color: 0xd8232a,
      ...(image && i === parts.length - 1 ? { image: { url: `attachment://${basename(image)}` } } : {}),
    }],
  }));
}

/** One webhook call: JSON, or multipart with the file the embed names as attachment://. */
export function request(body, image) {
  const name = image && basename(image);
  if (!name || !JSON.stringify(body).includes(`attachment://${name}`)) {
    return { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  }
  const form = new FormData();
  form.append("payload_json", JSON.stringify({ ...body, attachments: [{ id: 0, filename: name }] }));
  form.append("files[0]", new Blob([readFileSync(image)], { type: "image/png" }), name);
  return { body: form };
}

/** The messages for one release: the first pings @everyone and carries the title and the link, the last only the link. */
export function messages(release, image) {
  if (release.prerelease) return betaMessages(release, image);
  const version = String(release.tag_name).replace(/^v/, "");
  const parts = splitBody(release.body);
  if (!parts.length) parts.push("");
  const notes = parts.map((description, i) => ({
    ...(i === 0 ? { content: "@everyone", allowed_mentions: { parse: ["everyone"] } } : { allowed_mentions: { parse: [] } }),
    embeds: [{
      ...(i === 0 ? { title: `BLECHTRIBE ${version} ist da`, url: release.html_url } : {}),
      description,
      color: 0xd8232a,
    }],
  }));
  return [...notes, { allowed_mentions: { parse: [] }, content: release.html_url }];
}

async function main() {
  const release = JSON.parse(readFileSync(process.argv[2], "utf8"));
  const at = process.argv.indexOf("--image");
  const image = at > 0 && existsSync(process.argv[at + 1]) ? process.argv[at + 1] : null;
  const name = release.prerelease ? "DISCORD_BETA_WEBHOOK" : "DISCORD_WEBHOOK";
  const hook = process.env[name];
  if (!hook) {
    console.log(`${name} fehlt, nichts gepostet.`);
    return;
  }
  for (const body of messages(release, image)) {
    const r = await fetch(`${hook}?wait=true`, { method: "POST", ...request(body, image) });
    if (!r.ok) throw new Error(`Discord antwortet ${r.status}: ${await r.text()}`);
  }
  console.log(`${release.tag_name} gepostet.`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
