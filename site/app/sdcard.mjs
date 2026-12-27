/**
 * The virtual SD card of the emulator. The card is one fixed folder on this computer, in
 * ~/.gelumpe/sd/card, laid out the way the firmware expects (KORG/...). The switch puts the card in or takes it out,
 * through the emulator service's routes under /sd (tools/emu/server.py). Its files are on the page SD-Karte (card()).
 * Formatting is the firmware's own: DATA UTILITY, CARD FORMAT.
 *
 * While the card is in, the folder is write-protected and only the emulated Electribe changes
 * it. The card goes in and out also while the Electribe runs.
 *
 * With an SD card in the computer or the phone the person chooses which one goes in; theirs goes in as a copy (card-copy.mjs).
 *
 * The ESX-1's emulator has a SmartMedia card in the same way, a folder too (tools/esx/emu/server.py, the same /sd
 * routes): while the emulator shows the ESX-1 (`emulator.model`), the panel talks to its service. The page SD-Karte does
 * not have that card, so a button shows its folder in the file manager, which only the service can open.
 *
 * Mounting: the panel reads the link from `emulator.link` and takes a new one through
 * connect(). `heading: false` leaves out the title when the host already names the block; `bar: true`
 * lays it out for the navbar, the switch and "SmartMedia-Karte öffnen" in a row, the state for screen readers only.
 *
 *   const sd = sdcardPanel(node, emulator, { bar: true });
 *   sd.connect(found.link);       // when the link changes later
 */
import { chooseCard, settleCopy } from "./card-copy.mjs";
import { EmulatorCard } from "./emulator-card.mjs";
import { el } from "./fields.mjs";
import { toast } from "./toast.mjs";
import { appLog, emuBase, phoneEmulator } from "./emu-link.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";

const STYLE = new URL("./sdcard.css", import.meta.url).href;

/** What the panel shows for a state answered by GET /sd; a pure function so it can be tested. */
export function cardView(state) {
  if (!state?.available) return { available: false, checked: false, canOpen: false, line: t("sd.notConnected"), busy: false, error: "" };
  const busy = !!state.busy;
  return {
    available: true,
    checked: !!state.inserted,
    canOpen: true,
    line: busy ? t("sd.writing") : state.inserted ? t("sd.inserted") : t("sd.notInserted"),
    busy,
    error: state.error || "",
  };
}

export function sdcardPanel(root, emulator = null, { heading = true, bar = false } = {}) {
  if (typeof document !== "undefined" && !document.querySelector("link[data-cee-sd]")) {
    const css = el("link", { rel: "stylesheet", href: STYLE });
    css.setAttribute("data-cee-sd", "");
    document.head.append(css);
  }
  let explicit = null;
  let state = { available: false };
  let working = false;
  let events = null;
  let refreshTimer = null;
  let asked = false;                         // about a copy an earlier run left in the emulator
  let card = null;                           // the card as the page SD-Karte shows it

  /** The emulated device whose card this is: "e2" or "esx". */
  const model = () => emulator?.model ?? "e2";
  const link = () => {
    const l = explicit ?? emulator?.link ?? null;
    const to = model() === "esx" ? l?.esx ?? null : l;
    return to && emuBase(to) ? to : null;
  };

  /** Asks the service: `body` is JSON text or bytes; the answer is an object, or bytes for a file. */
  const api = async (method, path, body = "{}") => {
    const l = link();
    if (!l) throw new Error(window.__GELUMPE_MOBILE ? t("emu.notStarted") : window.__GELUMPE_APP ? t("sd.appEmuDown", { log: appLog(model()) }) : t(model() === "esx" ? "sd.esx.noLink" : "sd.noLink"));
    let res;
    try {
      res = await fetch(`${emuBase(l)}${path}`, {
        method, body: method === "POST" ? body : undefined, headers: { "X-Emu-Token": l.token, ...(method === "POST" ? { "Content-Type": "application/json" } : {}) },
      });
    } catch {
      throw new Error(window.__GELUMPE_MOBILE ? t("emu.lost.mobile") : window.__GELUMPE_APP ? t("sd.appEmuSilent", { log: appLog(model()) }) : t("sd.emuSilent", { port: l.port }));
    }
    if (res.headers.get("content-type") === "application/octet-stream") return new Uint8Array(await res.arrayBuffer());
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || t("sd.emuStatus", { status: res.status })), { status: res.status });
    return data;
  };

  // ---- parts of the page -------------------------------------------------------
  const status = el("p", { className: "muted", id: "cee-sd-status", role: "status", ariaLive: "polite" });
  const inserted = el("input", { type: "checkbox", id: "cee-sd-inserted" });
  inserted.setAttribute("role", "switch");
  // In the navbar it is a row of the settings menu, with the folder in front.
  const open = bar
    ? el("button", { type: "button", className: "cee-mode-item", id: "cee-sd-open" })
    : el("button", { type: "button", className: "btn", id: "cee-sd-open", textContent: t("common.open") });
  const title = el("h2", { className: "ui-section-title" });
  /** The card by its kind: the Electribe 2 takes an SD card, the ESX-1 a SmartMedia card. */
  let named = null;
  const name = () => {
    if (named === model()) return;
    named = model();
    const esx = named === "esx";
    open.hidden = !esx;
    if (bar) open.replaceChildren(icon("folder"), t("sd.esx.openCard"));
    title.textContent = t(esx ? "sd.esx.title" : "sd.title");
  };
  let shownError = "";                       // the card's own error, toasted once when it comes up

  // What goes wrong in the background goes to a toast that goes away again; the line only says the state of the card.
  // An action the user started says its error in a toast that stays (run).
  let toldProblem = "";
  const say = (text) => { if (text !== toldProblem) toast(text, "info"); toldProblem = text; };

  function render() {
    name();
    const view = cardView(state);
    if (view.error && view.error !== shownError) toast(view.error, "info");
    shownError = view.error || "";
    status.textContent = view.line;
    inserted.checked = view.checked;
    inserted.disabled = !view.available || working;
    open.disabled = !view.canOpen || working;
  }

  // ---- data --------------------------------------------------------------------
  async function load() {
    state = await api("GET", "/sd").catch(e => { if (e.status === 404) return { available: false }; throw e; });
    toldProblem = "";
    render();
    if (state.copy && !state.inserted && !asked && !working) void run(() => settleCopy(api));
    asked ||= model() !== "esx";
  }

  /** One action at a time: the controls stay off until it is done, errors go to the toast. */
  async function run(action) {
    if (working) return;
    // A control that goes off loses the focus; it gets it back after the action.
    const held = [inserted, open].find(n => n === document.activeElement);
    working = true;
    render();
    try {
      await action();
    } catch (e) {
      toast(e?.message ?? e, "error");
    } finally {
      working = false;
      try { await load(); } catch (e) { say(e.message); }
      if (document.activeElement === document.body) held?.focus({ preventScroll: true });
    }
  }

  // ---- events from the service ---------------------------------------------------
  function listen() {
    events?.close();
    const l = link();
    if (!l || typeof EventSource === "undefined") return;
    events = new EventSource(`${emuBase(l)}/events?token=${encodeURIComponent(l.token)}`);
    let seen = null;
    events.addEventListener("status", e => {
      const s = JSON.parse(e.data);
      const now = `${s.state}|${s.card?.name ?? ""}`;
      if (now !== seen) { seen = now; refreshSoon(); }
    });
    events.addEventListener("sd", e => {
      const { busy } = JSON.parse(e.data);
      state = { ...state, busy };
      render();
      if (!busy) refreshSoon();            // the firmware stopped writing: look again
    });
  }

  function refreshSoon() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => { if (!working) load().catch(e => say(e.message)); }, 400);
  }

  // ---- controls ------------------------------------------------------------------
  inserted.addEventListener("change", () => {
    const want = inserted.checked;
    run(async () => {
      const waiting = state.copy;
      if (want && !await chooseCard(api, state)) return;
      state = await api("POST", want ? "/sd/insert" : "/sd/eject");
      render();
      if (!want && state.copy) await settleCopy(api);
      else if (waiting) toast(t("sd.copy.in", { volume: waiting.volume }), "info");     // it went in without a question
    });
  });

  open.addEventListener("click", () => run(async () => {
    const phone = phoneEmulator();
    if (!phone) return api("POST", "/sd/open");
    // The phone's file manager only hides what it cannot do, so the page says why.
    if (state.inserted) toast(t("sd.openReadOnly"), "info");
    return phone.card(model());
  }));

  // ---- layout --------------------------------------------------------------------
  if (bar) {
    status.className = "ui-sr-only";
    root.replaceChildren(
      el("label", { className: "ui-switch cee-sd-switch cee-emu-row" }, [inserted, el("span", { className: "ui-switch-track", ariaHidden: "true" }), t("sd.cardIn")]),
      open,
      status,
    );
  } else root.replaceChildren(...[
    heading ? el("div", { className: "ui-section-head" }, [title]) : null,
    el("div", { className: "actions cee-sd-actions" }, [
      el("label", { className: "ui-switch" }, [inserted, el("span", { className: "ui-switch-track", ariaHidden: "true" }), t("sd.insert")]),
      open,
    ]),
    status,
  ].filter(Boolean));
  render();
  if (link()) { listen(); load().catch(e => say(e.message)); }

  return {
    /** Use another link to the service, e.g. after the page found it; null once it has ended. */
    connect(next) {
      explicit = next;
      asked = false;
      listen();
      if (!link()) {
        state = { available: false };
        render();
        // The Electribe 2's service runs and the ESX-1's does not: load() says how to start it.
        if (!next || model() !== "esx") return;
      }
      load().catch(e => say(e.message));
    },
    refresh: () => load(),
    /** The Electribe 2's card as one of the cards of the page SD-Karte, the same object as long as it is the same card; null without a service. */
    async card() {
      if (model() === "esx" || !link()) return null;
      const now = await api("GET", "/sd").catch(() => null);
      if (!now?.available) return null;
      const root = now.copy ? `emulator:${now.copy.root}` : "emulator";
      if (card?.root !== root) card = new EmulatorCard(api, root);
      return card;
    },
  };
}
