/**
 * The welcome's hero in motion: Blechy stands at the end of the lead, rides up with the page until he reaches the
 * middle of the screen, then falls spinning onto the first card below him and stands there. He dances only while he
 * falls. The power key on the drawn Electribe lights its display for a few seconds, and links marked `data-scroll`
 * glide to their section instead of changing the page. With reduced motion (html[data-motion="reduce"]) the CSS stops
 * every animation and Blechy falls without spinning.
 */

/** How strongly he speeds up while falling, per pixel scrolled. */
export const GRAVITY = 0.0015;

/** How long the display stays lit after the power key, in ms. */
export const DISPLAY_ON = 5000;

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
  return { x: start.x + (end.x - start.x) * p, y, turn: 720 * p, standing: p <= 0 || p >= 1, size };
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

/** Starts the hero of `welcome` (the welcome view). Returns `update()` to call when the view may have changed. */
export function startHero(welcome) {
  const hero = welcome?.querySelector(".cee-start-hero");
  const lead = welcome?.querySelector(".cee-start-lead");
  const source = welcome?.querySelector(".cee-start-blechy");
  if (!hero || !lead || !source) return { update() {} };
  welcome.classList.add("cee-start-anim");
  const narrow = matchMedia("(max-width: 820px)");
  const cards = welcome.querySelectorAll("#cee-start-cards .cee-start-feature");

  const bly = source.cloneNode(true);
  bly.className = "cee-bly-fall cee-start-anim is-intro";
  bly.hidden = true;
  document.body.append(bly);

  let queued = false;
  const frame = () => {
    queued = false;
    const shown = !welcome.hidden && !welcome.closest("[hidden]") && !!welcome.offsetParent;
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
    const turn = document.documentElement.dataset.motion === "reduce" ? 0 : at.turn;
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
  for (const node of [welcome, welcome.closest(".ui-tabpanel")]) if (node) watch.observe(node, { attributes: true, attributeFilter: ["hidden"] });
  // The fonts and the intro settle the lead's last line; measure again once they have.
  document.fonts?.ready.then(update);
  setTimeout(update, 1200);
  frame();

  const display = welcome.querySelector(".cee-start-dev-display");
  let lit = 0;
  welcome.querySelector("#cee-start-power")?.addEventListener("click", () => {
    display?.classList.add("is-on");
    clearTimeout(lit);
    lit = setTimeout(() => display?.classList.remove("is-on"), DISPLAY_ON);
  });

  welcome.addEventListener("click", event => {
    const link = event.target.closest?.("a[data-scroll]");
    const target = link && welcome.querySelector(link.getAttribute("href"));
    if (!target) return;
    event.preventDefault();
    target.scrollIntoView({ behavior: document.documentElement.dataset.motion === "reduce" ? "auto" : "smooth", block: "start" });
  });

  return { update };
}
