/**
 * "Neue Version verfügbar" in the installed app. The app (src-tauri) tells the
 * page its version (installedApp); a browser has none and shows nothing. The latest release comes from the public GitHub API. While the
 * repository is private that answers 404, which is quietly no news. A click
 * installs it from inside the app (src-tauri/src/update.rs): in place with a
 * restart where the updater can, else through the downloaded installer; on
 * Android through the downloaded APK and Android's own install dialog.
 * With "Beta-Versionen installieren" on (settings.mjs) the beta counts too: the
 * prerelease "beta" that .github/workflows/beta.yml replaces each time it runs
 * on develop, named by its version ("1.5.0-beta.12"). The newer of the two wins.
 */
import { RELEASE_NOTES } from "../../data/release-notes.mjs";
import { text as messageText } from "../../src/text.mjs";
import { t } from "./i18n.mjs";

const REPO = "KuhlerBuhler/kuhlers-gelumpe";
const SEEN = "gelumpe.newsSeen";
const EVERY_MS = 4 * 60 * 60 * 1000;

/** What the installed app says about itself, `{ version, ... }`: the desktop app or the Android app; undefined in a browser. */
export const installedApp = (scope = globalThis) => scope.__GELUMPE_APP ?? scope.__GELUMPE_MOBILE;

export const BETA_TAG = "beta";
const BETA_NAME = /^\d+\.\d+\.\d+-beta\.\d+$/;

/**
 * True when version `a` is newer than `b`; both "1.2.3", with or without a leading v. A beta ("1.5.0-beta.12") comes
 * before its version: 1.5.0 is newer than every 1.5.0-beta.N, and a higher N is newer.
 */
export function isNewer(a, b) {
  const split = v => String(v).replace(/^v/, "").split("-beta.");
  const n = v => v.split("-")[0].split(".").map(x => parseInt(x, 10) || 0);
  const [[xa, xb], [ya, yb]] = [split(a), split(b)];
  const [x, y] = [n(xa), n(ya)];
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  }
  if (xb === undefined || yb === undefined) return xb === undefined && yb !== undefined;
  return (parseInt(xb, 10) || 0) > (parseInt(yb, 10) || 0);
}

/** The version a release stands for: its tag, or for the beta its name. Null for anything else. */
export function releaseVersion(release) {
  if (typeof release?.tag_name !== "string" || typeof release.html_url !== "string") return null;
  if (release.tag_name !== BETA_TAG) return release.tag_name;
  return release.prerelease === true && BETA_NAME.test(release.name ?? "") ? release.name : null;
}

/** Whether `release` carries the APK of exactly its version: the beta gets its APK some time after it is published. */
export function hasApk(release) {
  const end = `_${releaseVersion(release)?.replace(/^v/, "")}_arm64.apk`;
  return !!release?.assets?.some(a => a.name?.endsWith(end));
}

async function fetchRelease(path, fetchImpl) {
  try {
    const res = await fetchImpl(`https://api.github.com/repos/${REPO}/releases/${path}`, { headers: { Accept: "application/vnd.github+json" } });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

/**
 * The release of a newer version, or null; with `beta` the beta too, the newer of the two. `apk`: only releases an
 * Android phone can install count. Never throws.
 */
export async function newerRelease(current, fetchImpl = fetch, { beta = false, apk = false } = {}) {
  const found = await Promise.all([fetchRelease("latest", fetchImpl), beta ? fetchRelease(`tags/${BETA_TAG}`, fetchImpl) : null]);
  let best = null;
  for (const release of found) {
    const version = releaseVersion(release);
    if (version && (!apk || hasApk(release)) && isNewer(version, current) && (!best || isNewer(version, releaseVersion(best)))) best = release;
  }
  return best;
}

/**
 * Downloads and installs `release` through the app's update_install command. `label` shows the progress;
 * any failure goes to the toast and the release page opens instead. Never throws.
 */
export async function installRelease(release, { core = globalThis.__TAURI__?.core, toast, label = () => {}, openPage }) {
  const idle = t("nav.update");
  try {
    if (!core?.invoke || !core.Channel) throw new Error(t("update.cannot"));
    const events = new core.Channel();
    events.onmessage = e => {
      if (e.stage === "install") label(t(e.inPlace ? "update.installingInPlace" : "update.installing"));
      else label(e.total ? t("update.loadingPercent", { percent: Math.floor(100 * e.received / e.total) }) : t("update.loading"));
    };
    label(t("update.loading"));
    const done = await core.invoke("update_install", { tag: release.tag_name, events });
    if (done.restarts) {
      label(t("update.restarts"));
      toast(t("update.restartsToast"), "ok");
    } else if (!done.file) {
      // Android's install dialog lies over the page; whoever cancels it finds the entry as before.
      label(idle);
    } else {
      label(done.quits ? t("update.quits") : t("update.opened"));
      toast(done.quits ? t("update.quitsToast") : t("update.downloaded", { file: done.file }), "ok");
    }
    return true;
  } catch (reason) {
    label(idle);
    toast(messageText("update.failed", { reason: reason?.message ?? reason }), "error");
    openPage(release.html_url);
    return false;
  }
}

/**
 * @param {HTMLAnchorElement} link the hidden entry at the top of the sidebar
 * @param {() => boolean} beta whether the beta counts, asked at every check; switching it ("cee:setting") checks again
 */
export function watchForUpdate(link, app = installedApp(), toast = () => {}, beta = () => false) {
  if (!app?.version) return;
  const text = link.querySelector("span");
  let release = null;
  let busy = false;
  link.addEventListener("click", async e => {
    if (!release || !window.__TAURI__?.core) return;
    e.preventDefault();
    if (busy) return;
    busy = true;
    await installRelease(release, { toast, label: t => { text.textContent = t; }, openPage: url => { window.location.href = url; } });
    busy = false;
  });
  // An empty answer (offline) keeps what an earlier check found, unless the beta switch changed what counts.
  const check = async (switched = false) => {
    const found = await newerRelease(app.version, fetch, { beta: beta(), apk: app.platform === "android" });
    if (busy || (!found && !switched)) return;
    release = found;
    if (found) link.href = found.html_url;
    link.hidden = !found;
  };
  check();
  setInterval(check, EVERY_MS);
  window.addEventListener("cee:setting", e => { if (e.detail?.id === "beta") check(true); });
}

/** The notes of every version after `seen` up to `current`, in the order of `news`; with nothing seen, the notes of `current` alone. */
export function unseenNews(current, seen, news = RELEASE_NOTES) {
  return news.filter(n => !isNewer(n.version, current) && (seen ? isNewer(n.version, seen) : !isNewer(current, n.version)));
}

/** Once after an update with news, a one-line toast that points to the changelogs; then the version counts as seen. Never throws. */
export function showNews(toast, app = installedApp(), storage = globalThis.localStorage) {
  if (!app?.version) return;
  try {
    const fresh = unseenNews(app.version, storage.getItem(SEEN));
    storage.setItem(SEEN, app.version);
    if (!fresh.length) return;
    const newest = fresh.reduce((a, b) => (isNewer(b.version, a.version) ? b : a));
    toast(t("update.news", { version: newest.version.replace(/\.0$/, "") }), "info", { long: true });
  } catch { /* no storage: no news, the app works as before */ }
}
