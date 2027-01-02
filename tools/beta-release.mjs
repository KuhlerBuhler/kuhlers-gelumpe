#!/usr/bin/env node
/**
 * The beta of .github/workflows/beta.yml: one prerelease with the tag "beta", replaced each time it runs on develop.
 * The app finds it when "Beta-Versionen installieren" is on (site/app/update.mjs, src-tauri/src/update.rs).
 *
 *   node tools/beta-release.mjs version <run number>
 *       prints the beta's version, e.g. 1.5.0-beta.12 (release-lib.mjs, betaVersion); reads the tags of origin
 *   node tools/beta-release.mjs publish <folder> <version> <sha>
 *       puts the built files of the folder and a latest.json on the release "beta" (needs GH_TOKEN). Without --yes
 *       it only prints what it would do.
 *
 * The release stays a prerelease and is never marked latest, so releases/latest (the stable updater, the download
 * links of the website) never points at it. A release created with the workflow's token starts no other workflow,
 * so neither the Discord post nor the container image follows it; both also skip prereleases.
 *
 * The order keeps the beta whole at every step: the new files go up first, then latest.json, which switches the
 * updater to them, and only then the files of the beta before are deleted.
 */
import { readdirSync, readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { BETA_TAG, UNICORN_SOURCE, betaVersion, updaterFiles, updaterManifest } from "./release-lib.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));

function run(cmd, args, { allowFail = false } = {}) {
  const r = spawnSync(cmd, args, { encoding: "utf8", cwd: root });
  if (r.status !== 0 && !allowFail) {
    process.stderr.write(r.stderr || "");
    throw new Error(`${cmd} ${args[0]} ${args[1] ?? ""} schlug fehl (${r.status})`);
  }
  return r;
}

/** Most lines the change list of a beta shows; the rest is counted. */
export const MAX_CHANGES = 25;

/** Longest change line; a longer title is cut so one line never fills a Discord message. */
const MAX_LINE = 200;
const PR_MERGE = /^Merge pull request #(\d+) from \S+/;
const BACKMERGE = /back-?merge/i;

/**
 * The change lines for the commits of a compare range, oldest first (messages as strings). Merges of pull requests give
 * the PR title (the first line of the message body) and "(#N)"; when there are any, only those count, and back-merges
 * are left out. Without PR merges the first lines of the commits that are no merges are used.
 * Returns { lines, more }: at most `max` lines and how many were cut.
 */
export function changeList(messages, max = MAX_CHANGES) {
  const prs = [];
  const plain = [];
  for (const message of messages) {
    const lines = String(message ?? "").replace(/\r\n/g, "\n").split("\n");
    const first = lines[0].trim();
    const pr = PR_MERGE.exec(first);
    if (pr) {
      const title = lines.slice(1).map(l => l.trim()).find(Boolean);
      if (BACKMERGE.test(first) || (title && BACKMERGE.test(title))) continue;
      prs.push(title ? `${title} (#${pr[1]})` : `Pull request #${pr[1]}`);
    } else if (first && !/^Merge /.test(first)) {
      plain.push(first);
    }
  }
  const all = [...new Set(prs.length ? prs : plain)].map(l => (l.length > MAX_LINE ? `${l.slice(0, MAX_LINE - 3)}...` : l));
  return { lines: all.slice(0, max), more: Math.max(0, all.length - max) };
}

/** The commit messages between two shas from GitHub's compare API (the checkout is shallow). null when it fails. */
export function compareMessages(repo, from, to, runner = run) {
  const r = runner("gh", ["api", "--paginate", `repos/${repo}/compare/${from}...${to}`, "--jq", ".commits[].commit.message | @json"], { allowFail: true });
  if (r.status !== 0) return null;
  try {
    return r.stdout.split("\n").filter(Boolean).map(line => JSON.parse(line));
  } catch {
    return null;
  }
}

/** The text of the beta release. The app reads the version from its name, not from here. `changes` is { lines, more } or null. */
export function betaBody(version, sha, changes = null) {
  const list = (heading, more) => changes?.lines.length
    ? ["", `### ${heading}`, "", ...changes.lines.map(l => `- ${l}`), ...(changes.more ? [`- ... ${more(changes.more)}`] : [])]
    : [];
  return [
    `Testversion ${version}, gebaut aus \`develop\` (${sha.slice(0, 7)}). Die nächste Beta ersetzt sie.`,
    "In der App: Einstellungen > Beta-Versionen installieren. Die App 1.5 muss einmal von Hand installiert werden, danach kommen die Betas von selbst.",
    ...list("Änderungen seit der letzten Beta", n => `und ${n} weitere`),
    "",
    "## English",
    "",
    `Test version ${version}, built from \`develop\` (${sha.slice(0, 7)}). The next beta replaces it.`,
    "In the app: Settings > Install beta versions. Install app 1.5 by hand once, then the betas come by themselves.",
    ...list("Changes since the last beta", n => `and ${n} more`),
    "",
  ].join("\n");
}

/** Which of the release's assets the new beta leaves behind. GitHub writes the spaces of a file name as dots. */
export function staleAssets(present, uploaded) {
  const keep = new Set(uploaded.map(name => name.replaceAll(" ", ".")));
  return present.filter(name => !keep.has(name));
}

const [command, ...args] = process.argv.slice(2);
const yes = args.includes("--yes");
const positional = args.filter(a => !a.startsWith("--"));

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (command === "version") {
    const tags = run("git", ["ls-remote", "--tags", "--refs", "origin"]).stdout.split("\n").map(l => l.split("refs/tags/")[1]).filter(Boolean);
    const notes = readdirSync(join(root, "release-notes")).filter(n => /^\d+\.\d+\.\d+\.md$/.test(n)).map(n => n.slice(0, -3));
    console.log(betaVersion({ tags, notes, run: positional[0] }));
  } else if (command === "publish") {
    const [folder, version, sha] = positional;
    if (!folder || !/^\d+\.\d+\.\d+-beta\.\d+$/.test(version ?? "") || !/^[0-9a-f]{40}$/.test(sha ?? "")) {
      console.error("Aufruf: node tools/beta-release.mjs publish <Ordner> <1.5.0-beta.12> <sha> [--yes]");
      process.exit(1);
    }
    const dir = resolve(folder);
    const names = readdirSync(dir).filter(n => n.includes(`_${version}_`) || UNICORN_SOURCE.test(n));
    const updater = updaterFiles(names, version);
    for (const f of updater.found) console.log(`  ok  ${f.name}  (Update ${f.platform})`);
    if (updater.missing.length) {
      console.error(`Ohne signierte Datei: ${updater.missing.join(", ")}. Eine Beta geht nur mit allen raus (TAURI_SIGNING_PRIVATE_KEY beim Bau gesetzt?).`);
      process.exit(1);
    }
    const manifest = updaterManifest(version, updater.found.map(f => ({ ...f, signature: readFileSync(join(dir, f.sig), "utf8") })), new Date().toISOString(), BETA_TAG);
    const scratch = mkdtempSync(join(tmpdir(), "beta-"));
    const latest = join(scratch, "latest.json");
    writeFileSync(latest, `${JSON.stringify(manifest, null, 2)}\n`);
    const body = join(scratch, "body.md");
    const files = names.map(n => join(dir, n));
    console.log(`Beta ${version} (${sha.slice(0, 7)}): ${files.length} Dateien und latest.json`);
    const repo = process.env.GITHUB_REPOSITORY || run("gh", ["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], { allowFail: true }).stdout.trim();
    // The commits since the beta before, read before the tag moves. No tag or a failing compare: no list, the publish goes on.
    const ref = `repos/${repo}/git/refs/tags/${BETA_TAG}`;
    let changes = null;
    const previous = repo ? run("gh", ["api", ref.replace("/refs/", "/ref/"), "--jq", 'select(.object.type == "commit") | .object.sha'], { allowFail: true }) : null;
    const old = previous?.status === 0 ? previous.stdout.trim() : "";
    if (/^[0-9a-f]{40}$/.test(old) && old !== sha) {
      const messages = compareMessages(repo, old, sha);
      if (messages) changes = changeList(messages);
      else console.log(`::warning::Die Änderungen seit ${old.slice(0, 7)} ließen sich nicht lesen, die Beta bekommt keine Liste.`);
    }
    writeFileSync(body, betaBody(version, sha, changes));
    if (!yes) {
      console.log("TROCKENLAUF: ohne --yes wird nichts veröffentlicht.");
      console.log(readFileSync(latest, "utf8"));
      console.log(readFileSync(body, "utf8"));
      process.exit(0);
    }
    const view = run("gh", ["release", "view", BETA_TAG, "--repo", repo, "--json", "assets", "--jq", ".assets[].name"], { allowFail: true });
    const exists = view.status === 0;
    const present = exists ? view.stdout.split("\n").filter(Boolean) : [];
    // The tag follows the build; where GitHub refuses that (a token without the workflows permission may not move a ref
    // across changed workflow files), it stays and the release text names the commit.
    if (run("gh", ["api", ref.replace("/refs/", "/ref/")], { allowFail: true }).status === 0) {
      const moved = run("gh", ["api", "-X", "PATCH", ref, "-f", `sha=${sha}`, "-F", "force=true"], { allowFail: true });
      if (moved.status !== 0) console.log(`::warning::Der Tag ${BETA_TAG} ließ sich nicht auf ${sha.slice(0, 7)} setzen: ${moved.stderr.trim()}`);
    }
    const flags = ["--repo", repo, "--title", version, "--notes-file", body, "--prerelease", "--latest=false"];
    if (exists) run("gh", ["release", "edit", BETA_TAG, ...flags]);
    else run("gh", ["release", "create", BETA_TAG, "--target", sha, ...flags]);
    run("gh", ["release", "upload", BETA_TAG, ...files, "--repo", repo, "--clobber"]);
    run("gh", ["release", "upload", BETA_TAG, latest, "--repo", repo, "--clobber"]);
    for (const name of staleAssets(present, [...names, "latest.json"])) {
      run("gh", ["release", "delete-asset", BETA_TAG, name, "--repo", repo, "--yes"]);
      console.log(`  --  ${name}  (gelöscht, von der Beta davor)`);
    }
    // What the app and the website rely on: the beta is a prerelease and releases/latest is still a release.
    const check = JSON.parse(run("gh", ["api", `repos/${repo}/releases/tags/${BETA_TAG}`]).stdout);
    const stable = run("gh", ["api", `repos/${repo}/releases/latest`, "--jq", ".tag_name"], { allowFail: true }).stdout.trim();
    if (!check.prerelease || stable === BETA_TAG) {
      console.error(`Die Beta ist kein Prerelease (${check.prerelease}) oder releases/latest zeigt auf sie (${stable}).`);
      process.exit(1);
    }
    console.log(`Beta ${version} veröffentlicht: ${check.html_url}; releases/latest bleibt ${stable || "(keins)"}`);
  } else {
    console.error("Aufruf: node tools/beta-release.mjs version <Laufnummer> | publish <Ordner> <Version> <sha> [--yes]");
    process.exit(1);
  }
}
