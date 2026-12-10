/**
 * The start page's hero in motion, on top of the welcome and the hub alike: the title's sentences take turns, Blechy
 * stands at the end of the lead, rides up with the page until he reaches the middle of the screen, then falls spinning
 * onto the first card below him (a feature card in the welcome, a state card in the hub) and stands there. He dances
 * only while he falls. The power key on the drawn Electribe lights its display for a few seconds, and links marked
 * `data-scroll` glide to their section instead of changing the page. With reduced motion (html[data-motion="reduce"])
 * the CSS stops every animation, the title shows all its sentences at once and Blechy falls without spinning.
 */

import { appFiles, systemOf } from "./changelog.mjs";
import { t } from "./i18n.mjs";

/** The newest release on GitHub, for a computer whose file could not be looked up. */
export const RELEASE_PAGE = "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest";
const API_LATEST = "https://api.github.com/repos/KuhlerBuhler/kuhlers-gelumpe/releases/latest";
const FETCHED = ["windows", "linux", "android"];

/**
 * What the hero's second button offers, by where the page runs: in the app the way to install BLECHTRIBE; in a
 * browser the app for this system. A Mac goes to the changelogs, which offer both Mac files, as a browser cannot tell
 * the Apple chip from Intel. `assets` are the newest release's files, null when they could not be loaded. Android gets
 * a button only once a release carries the APK; an iPhone gets none, as there is no app for it and Safari has no MIDI.
 * Returns { href, key, file } or null for no button.
 */
export function getFor({ inApp, system, assets }) {
  if (inApp) return { href: "#patcher", key: "start.get.install", file: false };
  if (system === "mac") return { href: "#changelog", key: "start.get.mac", file: false };
  if (!FETCHED.includes(system)) return null;
  const [found] = appFiles(assets ?? [], system);
  if (found) return { href: found.href, key: found.key, file: true };
  return system === "android" ? null : { href: RELEASE_PAGE, key: "start.get.app", file: false };
}

/** Fills the hero's second button (`link`, its text in a span) and looks the newest release up where it needs it. */
export function startGet(link, {
  inApp = !!(globalThis.window?.__GELUMPE_APP || globalThis.window?.__GELUMPE_MOBILE),
  system = systemOf(),
  fetchImpl = globalThis.fetch,
} = {}) {
  const text = link?.querySelector("span");
  if (!text) return Promise.resolve();
  const show = assets => {
    const get = getFor({ inApp, system, assets });
    link.hidden = !get;
    if (!get) return;
    link.href = get.href;
    text.dataset.i18n = get.key;
    text.textContent = t(get.key);
    const away = get.href.startsWith("https:") && !get.file;
    if (away) { link.target = "_blank"; link.rel = "noopener noreferrer"; } else { link.removeAttribute("target"); link.removeAttribute("rel"); }
  };
  show(null);
  if (inApp || !FETCHED.includes(system) || !fetchImpl) return Promise.resolve();
  return fetchImpl(API_LATEST, { headers: { Accept: "application/vnd.github+json" } })
    .then(res => (res.ok ? res.json() : null))
    .then(release => { if (Array.isArray(release?.assets)) show(release.assets); })
    .catch(() => {});
}

/** How strongly he speeds up while falling, per pixel scrolled. */
export const GRAVITY = 0.0015;

/** How long the display stays lit after the power key, in ms. */
export const DISPLAY_ON = 5000;

/** How long a title sentence stands, in ms: the first one longer, its intro takes two seconds of it. */
export const TITLE_FIRST = 6000;
export const TITLE_HOLD = 3500;

const reduced = () => document.documentElement.dataset.motion === "reduce";

/** The sentence after `index` of `count`: round and round, always the first with reduced motion. */
export function nextTitle(index, count, reduce = false) {
  return reduce || count < 2 ? 0 : (index + 1) % count;
}

/** How long sentence `index` stands before the next one comes. */
export const holdOf = index => (index === 0 ? TITLE_FIRST : TITLE_HOLD);

/**
 * Turns the title's sentences (`.cee-start-title-line`, the one shown carries `is-on`). A turn waits while the hero is
 * out of view; with reduced motion the CSS shows every sentence and the turns stop on the first.
 */
function rotateTitle(title, shown) {
  const lines = [...(title?.querySelectorAll(".cee-start-title-line") ?? [])];
  if (lines.length < 2) return;
  let at = 0;
  const tick = () => {
    const next = shown() || reduced() ? nextTitle(at, lines.length, reduced()) : at;
    if (next !== at) {
      at = next;
      lines.forEach((line, i) => line.classList.toggle("is-on", i === at));
    }
    setTimeout(tick, holdOf(at));
  };
  setTimeout(tick, holdOf(0));
}

/**
 * Where Blechy is for one scroll position. All values are page coordinates, measured as if the page were not
 * scrolled: `start` where he stands, `end` where he lands (the card's top, his feet on it), `hold` the screen line he
 * rides up to, `scroll` how far the page is scrolled. Returns his screen position, rotation and whether he stands.
 */
export function fallAt({ start, end, hold, scroll, size }) {
  const letGo = Math.max(0, start.y - hold);
  const atLetGo = start.y - letGo;
  const t = Math.max(0, scroll - letGo);
  // He drops by t + GRAVITY * t^2 while the card comes up by t: landing solves GRAVITY * tl^2 + 2 * tl = distance.
  const distance = Math.max(1, end.y - letGo - atLetGo);
  const tl = (-2 + Math.sqrt(4 + 4 * GRAVITY * distance)) / (2 * GRAVITY);
  const p = Math.min(1, t / tl);
  const y = scroll <= letGo ? start.y - scroll : p < 1 ? atLetGo + t + GRAVITY * t * t : end.y - scroll;
  return { x: start.x + (end.x - start.x) * p, y, turn: 360 * p, standing: p <= 0 || p >= 1, size };
}

/** An element's box without the translate and transform of its intro or scroll-in animation. */
function still(el) {
  const r = el.getBoundingClientRect();
  const cs = getComputedStyle(el);
  let dx = 0;
  let dy = 0;
  if (cs.translate && cs.translate !== "none") {
    const [tx, ty] = cs.translate.split(" ");
    dx += parseFloat(tx) || 0;
    dy += parseFloat(ty) || 0;
  }
  if (cs.transform && cs.transform !== "none") {
    const m = new DOMMatrix(cs.transform);
    dx += m.e;
    dy += m.f;
  }
  return { top: r.top - dy, left: r.left - dx, right: r.right - dx, height: r.height };
}

/** The card of the first row whose column holds x, else the nearest one of that row: he falls straight down. */
function landing(cards, x) {
  let row = [];
  let top = Infinity;
  for (const card of cards) {
    if (!card.offsetParent) continue;
    const k = still(card);
    if (k.top < top - 4) { top = k.top; row = [k]; } else if (Math.abs(k.top - top) <= 4) row.push(k);
  }
  let best = null;
  let gap = Infinity;
  for (const k of row) {
    const d = x < k.left ? k.left - x : x > k.right ? x - k.right : 0;
    if (d < gap) { gap = d; best = k; }
  }
  return best;
}

/** Starts the hero of the start page `page`. Returns `update()` to call when the view may have changed. */
export function startHero(page) {
  const hero = page?.querySelector(".cee-start-hero");
  const lead = page?.querySelector(".cee-start-lead");
  const source = page?.querySelector(".cee-start-blechy");
  startGet(page?.querySelector("#cee-start-get"));
  if (!hero || !lead || !source) return { update() {} };
  page.classList.add("cee-start-anim");
  const narrow = matchMedia("(max-width: 820px)");
  // He lands on what comes first below the hero: the welcome's feature cards or the hub's state cards.
  const cards = page.querySelectorAll("#cee-start-cards .cee-start-feature, #cee-start-status .cee-device-card");

  const bly = source.cloneNode(true);
  bly.className = "cee-bly-fall cee-start-anim is-intro";
  bly.hidden = true;
  document.body.append(bly);

  const inView = () => !page.closest("[hidden]") && !!hero.offsetParent;
  rotateTitle(hero.querySelector(".cee-start-title"), inView);

  let queued = false;
  const frame = () => {
    queued = false;
    const shown = inView();
    bly.hidden = !shown;
    if (!shown) return;
    const size = narrow.matches ? 64 : 72;
    const scroll = scrollY;
    const a = still(lead);
    // Where he stands: right at the end of the lead, his feet a little below its last line.
    const start = { x: narrow.matches ? a.right - size - 4 : a.right - 48, y: a.top + scroll + a.height - size + 28 };
    const card = landing(cards, start.x + size / 2);
    if (!card) { bly.hidden = true; return; }
    const end = { x: Math.min(Math.max(start.x, card.left + 8), card.right - size - 12), y: card.top + scroll - size + 4 };
    const at = fallAt({ start, end, hold: innerHeight * 0.5 - size / 2, scroll, size });
    const turn = reduced() ? 0 : at.turn;
    bly.classList.toggle("is-landed", at.standing);
    bly.style.width = bly.style.height = `${size}px`;
    bly.style.transform = `translate(${at.x}px, ${at.y}px) rotate(${turn}deg)`;
  };
  const update = () => { if (!queued) { queued = true; requestAnimationFrame(frame); } };
  addEventListener("scroll", update, { passive: true });
  addEventListener("resize", update);
  narrow.addEventListener?.("change", update);
  // Blechy hangs on the body, so he leaves with the page: watch the page and the view being hidden.
  const watch = new MutationObserver(update);
  for (const node of [page, ...page.querySelectorAll(".cee-start-view"), page.closest(".ui-tabpanel")]) if (node) watch.observe(node, { attributes: true, attributeFilter: ["hidden"] });
  // The fonts and the intro settle the lead's last line; measure again once they have.
  document.fonts?.ready.then(update);
  setTimeout(update, 1200);
  frame();

  const display = page.querySelector(".cee-start-dev-display");
  let lit = 0;
  page.querySelector("#cee-start-power")?.addEventListener("click", () => {
    display?.classList.add("is-on");
    clearTimeout(lit);
    lit = setTimeout(() => display?.classList.remove("is-on"), DISPLAY_ON);
  });

  page.addEventListener("click", event => {
    const link = event.target.closest?.("a[data-scroll]");
    const target = link && page.querySelector(link.getAttribute("href"));
    if (!target) return;
    event.preventDefault();
    target.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
  });

  return { update };
}
