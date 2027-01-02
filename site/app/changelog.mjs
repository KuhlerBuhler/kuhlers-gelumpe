/**
 * Changelogs: a download card for the newest release (the app for this system as buttons, the rest as links), then
 * the GitHub releases of the repository, newest first, laid out like GitHub's releases page, without the download
 * blocks of their notes. A release newer than the last one opened here puts a "!"
 * on the tab. While the repository is private the API answers 404 and the page
 * says so with a link. Versions GitHub no longer has, or all of them when it cannot
 * be reached, come from the notes the app carries (data/release-notes.mjs).
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { stateText } from "./state.mjs";
import { toast } from "./toast.mjs";
import { t, tNodes, locale, language } from "./i18n.mjs";
import { BETA_TAG, installedApp, isNewer } from "./update.mjs";
import { RELEASE_NOTES } from "../../data/release-notes.mjs";

const REPO = "KuhlerBuhler/kuhlers-gelumpe";
const SEEN = "cee.changelog.seen";
const PAGE = `https://github.com/${REPO}/releases`;

const read = () => { try { return localStorage.getItem(SEEN); } catch { return null; } };
const keep = tag => { try { localStorage.setItem(SEEN, tag); } catch {} };

/** Inline text with [label](https://...) links and **bold**; everything else stays text. */
function inline(text) {
  const out = [];
  const re = /\[([^\]]+)\]\((https:\/\/[^)\s]+)\)|\*\*([^*]+)\*\*|`([^`]+)`/g;
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    if (m[1]) out.push(el("a", { className: "cee-text-link", href: m[2], target: "_blank", rel: "noopener noreferrer", textContent: m[1] }));
    else if (m[3]) out.push(el("strong", { textContent: m[3] }));
    else out.push(el("code", { textContent: m[4] }));
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

/** The release notes: headings, lists (an indented item belongs to the one above) and paragraphs of GitHub's markdown, as DOM, never as HTML. */
export function notes(md) {
  const out = [];
  let list = null;
  let sub = null;
  let para = [];
  const flush = () => { if (para.length) out.push(el("p", {}, inline(para.join(" ")))); para = []; };
  for (const raw of String(md ?? "").split(/\r?\n/)) {
    const line = raw.trim();
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    const li = line.match(/^[-*]\s+(.*)$/);
    if (!line) { flush(); list = null; sub = null; continue; }
    if (h) { flush(); list = null; sub = null; out.push(el(h[1].length <= 2 ? "h3" : "h4", {}, inline(h[2]))); continue; }
    if (li) {
      flush();
      const parent = list?.lastElementChild;
      if (/^\s{2,}/.test(raw) && parent) {
        if (!sub) { sub = el("ul"); parent.append(sub); }
        sub.append(el("li", {}, inline(li[1])));
        continue;
      }
      sub = null;
      if (!list) { list = el("ul"); out.push(list); }
      list.append(el("li", {}, inline(li[1])));
      continue;
    }
    list = null;
    sub = null;
    para.push(line);
  }
  flush();
  return out;
}

const date = iso => new Date(iso).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" });

/**
 * The system the page runs on: "mac", "windows", "linux", "android" or "ios"; null when it is none of them. An iPhone
 * says "like Mac OS X" and an iPad says "Macintosh", so both are told apart from a Mac before the Mac check.
 */
export function systemOf(nav = globalThis.navigator) {
  const name = `${nav?.userAgentData?.platform ?? ""} ${nav?.platform ?? ""} ${nav?.userAgent ?? ""}`;
  if (/iphone|ipad|ipod/i.test(name) || (/mac/i.test(name) && nav?.maxTouchPoints > 1)) return "ios";
  if (/android/i.test(name)) return "android";
  if (/mac/i.test(name)) return "mac";
  if (/win/i.test(name)) return "windows";
  if (/linux|x11/i.test(name) && !/android/i.test(name)) return "linux";
  return null;
}

// A browser on a Mac says "Intel" on both kinds of Mac, so the Mac gets both files to choose from.
const APP_FILES = {
  mac: [[/_aarch64\.dmg$/i, "changelog.app.macArm"], [/_x64\.dmg$/i, "changelog.app.macIntel"]],
  windows: [[/(setup\.exe|\.msi)$/i, "changelog.app.windows"]],
  linux: [[/\.AppImage$/i, "changelog.app.linux"]],
  android: [[/\.apk$/i, "changelog.app.android"]],
};

/** The app files of a release for this system (both on a Mac), as links with their text key; none without an app. */
export function appFiles(assets = [], system = systemOf()) {
  return (APP_FILES[system] ?? []).map(([file, key]) => [assets.find(a => file.test(a.name)), key]).filter(([a]) => a)
    .map(([a, key]) => ({ href: a.browser_download_url, label: t(key), key }));
}

// Every app file of a release, in the order the card lists them, with the systems it is the main download for.
const ALL_FILES = [
  [/_aarch64\.dmg$/i, "changelog.app.macArm", "mac"],
  [/_x64\.dmg$/i, "changelog.app.macIntel", "mac"],
  [/(setup\.exe|\.msi)$/i, "changelog.app.windows", "windows"],
  [/\.AppImage$/i, "changelog.app.linux", "linux"],
  [/\.deb$/i, "changelog.app.linuxDeb", "linux"],
  [/\.apk$/i, "changelog.app.android", "android"],
];

const ext = name => name.match(/(\.AppImage|\.dmg|\.exe|\.msi|\.deb|\.apk)$/i)?.[1] ?? "";

/**
 * The download card of the newest release: the app files for this system as buttons (both on a Mac, AppImage and
 * .deb on Linux), the other systems' files as links, BLECH.patch, and which install hint this system needs.
 */
export function downloadPlan(assets = [], system = systemOf()) {
  const found = ALL_FILES.map(([file, key, sys]) => {
    const a = assets.find(x => file.test(x.name));
    return a && { href: a.browser_download_url, label: t(key), key, file: ext(a.name), sys };
  }).filter(Boolean);
  const patch = assets.find(a => a.name === "BLECH.patch");
  const main = found.filter(f => f.sys === system);
  return {
    main,
    others: found.filter(f => f.sys !== system),
    patch: patch ? patch.browser_download_url : null,
    hint: main.length && (system === "mac" || system === "windows") ? system : null,
  };
}

const MAC_COMMAND = 'xattr -dr com.apple.quarantine "/Applications/Kuhlers GELUMPE.app"';

/** The card above the list: the newest release's files for this system first, the rest below. */
function downloadCard(r) {
  const plan = downloadPlan(r.assets);
  if (!plan.main.length && !plan.others.length && !plan.patch) return null;
  const version = r.tag_name.replace(/^v/, "");
  const button = (d, i) => el("a", { className: `btn cee-get-btn${i === 0 ? " cee-primary" : ""}`, href: d.href }, [
    el("span", { className: "cee-get-label", textContent: d.label }),
    el("span", { className: "cee-get-file", textContent: d.file }),
  ]);
  const copy = el("button", { className: "btn", type: "button", textContent: t("changelog.copy") });
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(MAC_COMMAND); toast(t("changelog.copied"), "ok"); } catch { toast(messageText("plugins.noClipboard"), "error"); }
  });
  const hint = plan.hint === "mac"
    ? el("div", { className: "cee-get-hint" }, [el("span", { textContent: t("changelog.hint.mac") }), el("code", { textContent: MAC_COMMAND }), copy])
    : plan.hint === "windows" ? el("div", { className: "cee-get-hint" }, [el("span", { textContent: t("changelog.hint.windows") })]) : null;
  const link = d => el("a", { className: "cee-text-link", href: d.href, textContent: d.label });
  const more = [
    plan.others.length ? el("span", {}, [t(plan.main.length ? "changelog.others" : "changelog.systems"), " ", ...plan.others.flatMap((d, i) => (i ? [" · ", link(d)] : [link(d)]))]) : null,
    plan.patch ? el("span", { className: "cee-get-patch" }, tNodes("changelog.patchLine", { patch: el("a", { className: "cee-text-link", href: plan.patch, textContent: "BLECH.patch" }) })) : null,
  ].filter(Boolean);
  return el("section", { className: "ui-card ui-card--static cee-get" }, [
    el("div", { className: "cee-get-head" }, [
      el("span", { className: "cee-get-kicker", textContent: t("changelog.latest") }),
      el("h2", { textContent: t("changelog.title", { version }) }),
      el("span", { className: "muted", textContent: t("changelog.latestSub", { date: date(r.published_at), version }) }),
    ]),
    plan.main.length ? el("div", { className: "cee-get-buttons" }, plan.main.map(button)) : null,
    hint,
    more.length ? el("div", { className: "cee-get-more" }, more) : null,
  ]);
}

// The blocks tools/release-lib.mjs (downloadBlock) puts above the notes of each language: links, install hints, the patch.
const DOWNLOAD_BLOCK = [/^\*\*(Herunterladen|Download)\b/, /^- \*\*(Windows|Mac|Linux|Android)\b/, /^(Auf dem Mac nach|On the Mac, after)\b/,
  /^(Die vielen Dateien|You do not need the many files)\b/, /^\*\*(Ohne App patchen|Patch without the app)\*\*/];

/** A release body without the download blocks at the top of each language, for the release the person already has. */
export function withoutDownloads(body) {
  return String(body ?? "").replace(/\r\n/g, "\n").split(/^(## English[ \t]*)$/m).map(part => {
    const blocks = part.split(/\n[ \t]*\n/);
    let at = 0;
    while (at < blocks.length && (!blocks[at].trim() || DOWNLOAD_BLOCK.some(re => re.test(blocks[at].trim())))) at++;
    return at ? `\n${blocks.slice(at).join("\n\n")}` : part;
  }).join("");
}

/**
 * True for the release the installed app runs, and for the newest release when it is newer: the update button in the
 * navbar brings that one. Neither needs its downloads here. A browser has no installed version and keeps them all.
 */
export function hasIt(tag, latest, installed = installedApp()?.version) {
  if (!installed) return false;
  const same = !isNewer(tag, installed) && !isNewer(installed, tag);
  return same || (tag === latest && isNewer(latest, installed));
}

function release(r, latest) {
  // The newest release's files are in the card above; an older one links to its files on GitHub.
  const files = r.tag_name !== latest && !hasIt(r.tag_name, latest) && r.html_url;
  // The version is the heading and the way to the release on GitHub; the date stands beside it.
  const side = el("header", { className: "cee-release-side" }, [
    el("h2", {}, [el("a", { className: "cee-text-link", href: r.html_url, target: "_blank", rel: "noopener noreferrer", textContent: r.tag_name })]),
    el("time", { dateTime: r.published_at, textContent: date(r.published_at) }),
    r.prerelease ? stateText("warn", t("changelog.prerelease")) : null,
    files ? el("a", { className: "cee-text-link cee-release-files", href: r.html_url, target: "_blank", rel: "noopener noreferrer", textContent: t("changelog.filesOf") }) : null,
  ]);
  return el("article", { className: "cee-release" }, [
    side,
    el("div", { className: "cee-release-body" }, [
      r.name && r.name !== r.tag_name ? el("h3", { textContent: r.name }) : null,
      ...notes(withoutDownloads(releaseBody(r))),
    ]),
  ]);
}

/** Prefer a carried French translation even when the release was fetched from GitHub. */
export function releaseBody(r, carriedNotes = RELEASE_NOTES) {
  const version = r.tag_name.replace(/^v/, "");
  return language() === "fr" ? carriedNotes.find(n => n.version === version)?.fr ?? r.body : r.body;
}

/** A version from the notes the app carries, with English and German as fallbacks. */
function carried(n) {
  const body = n[language()] ?? n.en ?? n.de;
  return el("article", { className: "cee-release" }, [
    el("header", { className: "cee-release-side" }, [el("h2", { textContent: `v${n.version}` })]),
    el("div", { className: "cee-release-body" }, notes(body)),
  ]);
}

/** GitHub's releases and, for the versions it does not have, the carried notes; newest first. */
export function entries(releases = [], carriedNotes = RELEASE_NOTES) {
  const tags = new Set(releases.map(r => r.tag_name.replace(/^v/, "")));
  const all = [...releases.map(r => ({ version: r.tag_name, r })), ...carriedNotes.filter(n => !tags.has(n.version)).map(n => ({ version: n.version, n }))];
  return all.sort((a, b) => (isNewer(a.version, b.version) ? -1 : isNewer(b.version, a.version) ? 1 : 0));
}

const show = latest => e => (e.r ? release(e.r, latest) : carried(e.n));

/** How many versions the list shows before "Show older versions". */
export const FIRST_SHOWN = 5;

/** The versions, the first FIRST_SHOWN of them at once and a button for the rest. */
function versions(all, latest) {
  const head = all.slice(0, FIRST_SHOWN).map(show(latest));
  if (all.length <= FIRST_SHOWN) return head;
  const older = el("button", { className: "btn cee-releases-older", type: "button", textContent: t("changelog.older") });
  older.addEventListener("click", () => older.replaceWith(...all.slice(FIRST_SHOWN).map(show(latest))));
  return [...head, older];
}

/**
 * @param {HTMLElement} root the page
 * @param {HTMLElement[]} navEntries the nav entries that get the "!": the page's own, and the one it is folded under
 * @returns {{ opened(): void }}
 */
export function changelogPage(root, navEntries, fetchImpl = globalThis.fetch) {
  const list = el("div", { className: "cee-releases", "aria-live": "polite" }, [el("p", { className: "muted", textContent: t("changelog.loading") })]);
  const card = el("div", { className: "cee-get-slot" });
  root.append(el("h1", { className: "ui-sr-only", textContent: t("nav.changelog") }), card, list);
  let latest = null;
  const badges = navEntries.map(entry => {
    const badge = el("span", { className: "cee-nav-badge", textContent: "!", title: t("changelog.new") });
    badge.setAttribute("aria-label", t("changelog.new"));
    return [entry, badge];
  });
  const mark = () => {
    const unseen = latest && latest !== read();
    for (const [entry, badge] of badges) if (unseen) entry.append(badge); else badge.remove();
  };
  // The list loads at the start; that it could not is said once the page is opened, not on every start.
  let offline = false;
  (async () => {
    let releases = null;
    try {
      const res = await fetchImpl(`https://api.github.com/repos/${REPO}/releases?per_page=30`, { headers: { Accept: "application/vnd.github+json" } });
      // The beta (update.mjs) is a test build that the next beta replaces, no version of its own.
      if (res.ok) releases = (await res.json()).filter(r => !r.draft && r.tag_name !== BETA_TAG);
    } catch {}
    if (!releases?.length) {
      offline = true;
      list.replaceChildren(el("p", {}, tNodes("changelog.alsoOn", { github: el("a", { className: "cee-text-link", href: PAGE, target: "_blank", rel: "noopener noreferrer", textContent: "GitHub" }) })), ...versions(entries(), null));
      return;
    }
    const top = releases.find(r => !r.prerelease) ?? releases[0];
    latest = top.tag_name;
    // The app that already runs the newest release, or gets it from the update button, needs no card.
    if (!hasIt(latest, latest)) card.replaceChildren(downloadCard(top) ?? "");
    list.replaceChildren(
      el("div", { className: "cee-releases-head" }, [
        el("h2", { textContent: t("changelog.all") }),
        el("span", { className: "muted" }, tNodes("changelog.alsoOn", { github: el("a", { className: "cee-text-link", href: PAGE, target: "_blank", rel: "noopener noreferrer", textContent: "GitHub" }) })),
      ]),
      ...versions(entries(releases), latest),
    );
    if (!root.closest("[hidden]")) keep(latest);
    mark();
  })();
  return { opened() { if (offline) toast(t("changelog.offline"), "info"); if (latest) keep(latest); mark(); } };
}
