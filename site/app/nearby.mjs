/**
 * Files from one GELUMPE app straight to another over Bluetooth, and a phone that steers the Electribe at a computer (src-tauri/src/nearby/).
 * The dialog belongs to the whole app: it opens over every page when somebody sends a file here or asks to steer. The app side keeps the state; while there is something to see, it is read again and again.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { showJob, size } from "./job.mjs";
import { steerGuest, steerHost } from "./steer.mjs";
import { t } from "./i18n.mjs";

const toast = toastFor("app");
const READ_MS = 400;
const WISHES = { receive: "cee.nearby.receive", host: "cee.nearby.host" };
const running = transfer => !!transfer && transfer.step !== "done" && transfer.step !== "failed";

/** What went wrong, for people, by the word of the app side (commands.rs, session.rs). */
const REASONS = {
  off: "nearby.why.off", gone: "nearby.why.gone", radio: "nearby.why.radio", cancelled: "nearby.why.cancelled",
  peerCancelled: "nearby.why.peerCancelled", declined: "nearby.why.declined", wrongCode: "nearby.why.wrongCode", lost: "nearby.why.lost",
  silent: "nearby.why.silent", protocol: "nearby.why.protocol", checksum: "nearby.why.checksum", disk: "nearby.why.disk",
  file: "nearby.why.file", tooLarge: "nearby.why.tooLarge", busy: "nearby.why.busy",
};
const reason = (word, name) => t(REASONS[word] ?? "nearby.why.radio", { name });

let opening = null;
/** The one of the app; null where it cannot be done: on the website and on systems without a radio layer. */
export const openNearby = () => (opening ??= open());

async function open(scope = globalThis) {
  const invoke = scope.__TAURI__?.core?.invoke;
  if (!invoke) return null;
  try {
    const { supported } = await invoke("nearby_state");
    return supported ? nearby(invoke, !scope.__GELUMPE_MOBILE, scope.__TAURI__.core.Channel) : null;
  } catch { return null; }
}

function nearby(invoke, desktop, Channel) {
  const listeners = new Set();
  let state = { found: null, receiving: false, hosting: false, transfer: null };
  let file = null;                   // what is to be sent: { bytes, name }
  let asks = false;                  // a computer to steer is wanted
  let emulator = null;               // the drawing that steers or is steered
  let onSteer = async () => {};      // what the app does before a phone steers and after
  let side = null;                   // this page's end of a running steering (steer.mjs), and whom it is with
  let turning = null;                // the start of it
  let chosen = "";                   // the name of the device that was tapped
  let trouble = null;                // why the search for devices did not start
  let timer = null;
  let drawn = "";
  let step = null;

  const title = el("h2", { className: "ui-dialog-title", id: "cee-nearby-title" });
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", id: "cee-nearby-close", title: t("common.close") }, [icon("x")]);
  close.setAttribute("aria-label", t("common.close"));
  const body = el("div", { className: "ui-dialog-body cee-nearby-body" });
  const foot = el("footer", { className: "ui-dialog-foot" });
  // A tap beside it must not call a running transfer off.
  const dialog = el("dialog", { className: "ui-dialog ui-dialog-narrow", id: "cee-nearby-dialog" }, el("div", { className: "ui-dialog-box" }, [el("header", { className: "ui-dialog-head" }, [title, close]), body, foot]));
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.setAttribute("data-ui-static", "");
  document.body.append(dialog);

  const button = (id, label, onclick, primary = false) => el("button", { type: "button", className: primary ? "btn cee-primary" : "btn", id, textContent: label, onclick });
  const line = (textContent, id) => el("p", { className: "ui-break", id, textContent });
  const what = ({ name, bytes }) => line(t("nearby.file", { name, size: size(bytes) }), "cee-nearby-file");
  const digits = code => el("p", { className: "cee-nearby-code", id: "cee-nearby-code", textContent: `${code.slice(0, 3)} ${code.slice(3)}` });
  const answer = yes => invoke("nearby_answer", { yes });

  function show(heading, content, buttons = []) {
    title.textContent = heading;
    body.replaceChildren(...content.filter(Boolean));
    foot.replaceChildren(...buttons.filter(Boolean));
    foot.hidden = !foot.childElementCount;
  }

  const pass = text => invoke("nearby_pass", { text });
  const wanted = () => file || asks;
  function forget() {
    file = null;
    asks = false;
    void invoke("nearby_look", { on: false }).catch(() => {});
  }

  async function begin({ sends, peer }) {
    if (sends) {
      forget();
      const note = await onSteer({ peer, end });
      side = { sends, peer, ...steerGuest(pass, emulator, { onPower: note.power, onWhy: why => toast(why, "info") }) };
    } else {
      side = { sends, peer, ...steerHost(pass, emulator) };
      toast(t("nearby.steer.host.on", { peer }), "info");
    }
  }

  function finish() {
    const { sends, peer, stop } = side;
    side = null;
    stop();
    if (sends) void onSteer(null);
    else toast(t("nearby.steer.host.off", { peer }), "info");
  }

  async function hear(text) {
    if (!side) await read();
    await turning;
    side?.hear(JSON.parse(text));
  }

  function drawChoice() {
    const devices = state.found ?? [];
    const rows = devices.map(device => el("li", {}, el("button", { type: "button", className: "ui-row", onclick: () => (asks ? steer(device) : sendTo(device)) }, [
      el("span", { className: "ui-row-icon" }, [icon("bluetooth")]),
      el("span", { className: "ui-row-text" }, el("span", { className: "ui-row-title", textContent: device.name || t("nearby.unnamed") })),
    ])));
    show(t(asks ? "nearby.steer" : "nearby.send"), [
      file && what({ name: file.name, bytes: file.bytes.length }),
      rows.length ? el("ul", { className: "ui-list", id: "cee-nearby-devices" }, rows) : null,
      trouble ? el("p", { className: "cee-note", role: "alert", textContent: reason(trouble) }) : el("p", { className: "muted", role: "status", textContent: t(rows.length ? "nearby.searching.more" : asks ? "nearby.steer.searching" : "nearby.searching") }),
    ], trouble ? [button("cee-nearby-again", t("nearby.again"), look, true)] : []);
  }

  function drawTransfer(transfer) {
    const { sends, code, name, size: bytes, why } = transfer;
    const peer = transfer.peer || chosen || t("nearby.unnamed");
    const heading = t(transfer.steers ? "nearby.steer" : sends ? "nearby.send" : "nearby.receive");
    const cancel = button("cee-nearby-cancel", t("common.cancel"), end);
    step = null;
    if (transfer.step === "connecting") show(heading, [el("p", { role: "status", textContent: t("nearby.connecting", { peer }) })], [cancel]);
    if (transfer.step === "code") {
      if (sends) show(heading, [line(t("nearby.code.ask", { peer })), digits(code)], [button("cee-nearby-no", t("nearby.code.no"), () => answer(false)), button("cee-nearby-yes", t("nearby.code.yes"), () => answer(true), true)]);
      else show(t("nearby.connect"), [line(t("nearby.knock", { peer })), code && digits(code)], [button("cee-nearby-no", t("nearby.decline"), () => answer(false))]);
    }
    if (transfer.step === "waiting") show(heading, [el("p", { role: "status", textContent: t("nearby.waiting", { peer }) }), code && digits(code)], [cancel]);
    if (transfer.step === "offer") show(heading, [line(t("nearby.offer", { peer })), what({ name, bytes }), code && line(t("nearby.offer.code", { peer })), code && digits(code)], [button("cee-nearby-no", t("nearby.decline"), () => answer(false)), button("cee-nearby-yes", t("nearby.accept"), () => answer(true), true)]);
    if (transfer.step === "allow") show(heading, [line(t("nearby.steer.ask", { peer })), code && line(t("nearby.offer.code", { peer })), code && digits(code)], [button("cee-nearby-no", t("nearby.decline"), () => answer(false)), button("cee-nearby-yes", t("nearby.accept"), () => answer(true), true)]);
    if (transfer.step === "moving") {
      const job = el("div", { className: "ui-job", id: "cee-nearby-job" });
      show(heading, [line(t(sends ? "nearby.moving.to" : "nearby.moving.from", { peer }))]);
      step = showJob(job, name, { id: "cee-nearby-cancel", cancel: end });
      body.append(job);
    }
    if (transfer.step === "done") show(t(sends ? "nearby.sent" : "nearby.kept"), [line(sends ? t("nearby.sent.to", { name, peer }) : t("nearby.kept.where", { name }))], [
      !sends && desktop && button("cee-nearby-show", t("nearby.show"), () => invoke("nearby_show").catch(e => toast(String(e), "error"))),
      button("cee-nearby-done", t("common.close"), end, true),
    ]);
    if (transfer.step === "failed") show(transfer.steers ? heading : t(sends ? "nearby.failed" : "nearby.failed.receive"), [el("p", { role: "alert", textContent: transfer.steers && why === "declined" ? t("nearby.steer.declined", { peer }) : reason(why, peer) })], [
      button("cee-nearby-done", t("common.close"), end),
      sends && (file || transfer.steers) && button("cee-nearby-again", t("nearby.again"), again, true),
    ]);
  }

  function draw() {
    const { transfer } = state;
    const seen = transfer?.step === "steering" ? null : transfer ? { ...transfer, done: 0 } : wanted() ? [state.found, trouble] : null;
    // Only a real change draws anew: the focus and a half-pressed button stay.
    const now = JSON.stringify(seen);
    if (now !== drawn) {
      drawn = now;
      if (transfer) drawTransfer(transfer);
      else if (wanted()) drawChoice();
    }
    if (transfer?.step === "moving") step?.(transfer.done, transfer.size);
    if (seen && !dialog.open) window.ui?.openDialog ? window.ui.openDialog(dialog) : dialog.showModal();
    if (!seen && dialog.open) dialog.close();
  }

  async function read() {
    clearTimeout(timer);
    try { state = await invoke("nearby_state"); } catch { /* read again */ }
    const { transfer } = state;
    if (transfer?.step === "steering" && !side) turning ??= begin(transfer).finally(() => { turning = null; });
    if (side && transfer?.step !== "steering") finish();
    // Who only lets others steer has nothing to answer to when that ends, and who ends it here knows.
    if (transfer?.step === "failed" && (transfer.sends ? transfer.steers && transfer.why === "cancelled" : transfer.steers || !state.receiving)) {
      if (transfer.sends) forget();
      await invoke("nearby_close");
      state.transfer = null;
    }
    draw();
    for (const listener of listeners) listener(state);
    clearTimeout(timer);
    if (wanted() || state.receiving || state.hosting || state.transfer) timer = setTimeout(read, READ_MS);
  }

  async function look() {
    trouble = null;
    draw();
    try { await invoke("nearby_look", { on: true }); } catch (e) { trouble = String(e?.message ?? e); }
    // Closed while the system asked for the permission: nobody waits for devices any more.
    if (!wanted()) await invoke("nearby_look", { on: false });
    await read();
  }

  async function sendTo(device) {
    chosen = device.name;
    const headers = { "x-file-name": encodeURIComponent(file.name), "x-nearby-id": device.id };
    try { await invoke("nearby_send", file.bytes, { headers }); } catch (e) { toast(reason(String(e?.message ?? e), device.name), "error"); }
    await read();
  }

  async function steer(device) {
    chosen = device.name;
    try { await invoke("nearby_steer", { id: device.id }); } catch (e) { toast(reason(String(e?.message ?? e), device.name), "error"); }
    await read();
  }

  /** Back to the list of devices with the same wish. */
  async function again() {
    asks = !file;
    await invoke("nearby_close");
    await look();
  }

  /** Calls off what runs; the app side then says so. Otherwise the dialog closes. */
  async function end() {
    const active = running(state.transfer);
    await invoke("nearby_close");
    if (!active) {
      if (wanted()) forget();
      state.transfer = null;
      draw();
    }
    await read();
  }

  close.addEventListener("click", end);
  dialog.addEventListener("cancel", e => { e.preventDefault(); void end(); });

  return {
    /** Opens the dialog with the devices in reach. */
    send(bytes, name) {
      file = { bytes, name };
      chosen = "";
      drawn = "";
      state.found = null;
      void look();
      void read();
    },
    /** Opens the dialog with the computers in reach whose Electribe can be steered. */
    steer() {
      asks = true;
      file = null;
      chosen = "";
      drawn = "";
      state.found = null;
      void look();
      void read();
    },
    /** Ends a steering from here. */
    leave: () => (side || turning ? end() : undefined),
    /** Lets others send files here ("receive") or steer the Electribe here ("host"), or stops it; the wish outlives the app. Gives whether they can now. */
    async let(what, on) {
      localStorage.setItem(WISHES[what], on ? "1" : "");
      if (what === "host" && !on && side) await end();
      try { await invoke(`nearby_${what}`, { on }); } catch (e) {
        localStorage.removeItem(WISHES[what]);
        toast(reason(String(e?.message ?? e)), "error");
      }
      await read();
      return what === "host" ? state.hosting : state.receiving;
    },
    /** Takes up what was switched on the last time. `steers({ peer, end })` before this app steers a computer, gives `{ power(on) }`; `steers(null)` after. */
    start(panel, steers) {
      emulator = panel;
      onSteer = steers;
      const page = new Channel();
      page.onmessage = text => void hear(text);
      void invoke("nearby_listen", { page }).catch(() => {});
      for (const what of Object.keys(WISHES)) if (localStorage.getItem(WISHES[what])) void this.let(what, true);
    },
    /** `listener(state)` after every reading. */
    watch(listener) { listeners.add(listener); listener(state); },
  };
}

/** The switch of one of the two wishes; it follows what the app side really does. */
function nearbySwitch(api, what, id, text, className = "") {
  const toggle = el("input", { type: "checkbox", role: "switch", id });
  toggle.addEventListener("change", async () => {
    toggle.disabled = true;
    toggle.checked = await api.let(what, toggle.checked);
    toggle.disabled = false;
  });
  api.watch(state => { if (!toggle.disabled) toggle.checked = what === "host" ? state.hosting : state.receiving; });
  return el("label", { className: `ui-switch ${className}`.trim() }, [toggle, el("span", { className: "ui-switch-track", ariaHidden: "true" }), text]);
}

/** The row for the emulator page's settings: a phone picks the computer to steer and ends it there, a computer lets a phone steer. */
export function steerControl(api, { phone }) {
  if (!phone) return { node: nearbySwitch(api, "host", "cee-nearby-host", el("span", { textContent: t("nearby.steer.host") }), "cee-emu-row cee-mode-switch"), steering() {} };
  let steers = false;
  const text = el("span", { textContent: t("nearby.steer") });
  const node = el("button", { type: "button", className: "cee-mode-item", id: "cee-nearby-steer", onclick: () => (steers ? api.leave() : api.steer()) }, [icon("bluetooth"), text]);
  return { node, steering(on) { steers = on; text.textContent = t(on ? "nearby.steer.end" : "nearby.steer"); } };
}

/** The button that sends what `file()` gives, `{ bytes, name }`, for the row next to saving it; it stays hidden where the app cannot. */
export function sendButton(id, file) {
  const button = el("button", { type: "button", className: "btn", id, hidden: true }, [icon("bluetooth"), el("span", { textContent: t("nearby.button") })]);
  openNearby().then(api => {
    if (!api) return;
    button.hidden = false;
    button.addEventListener("click", () => { const { bytes, name } = file(); api.send(bytes, name); });
  });
  return button;
}

/** The section of the settings page: a file to send, and the switch that lets others send files here. */
export function nearbySection(api) {
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-nearby-pick" });
  const zone = el("label", { className: "ui-dropzone", id: "cee-nearby-zone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("nearby.drop") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  pick.addEventListener("change", async () => {
    const file = pick.files?.[0];
    pick.value = "";
    zone.querySelector(".ui-dropzone-files").textContent = "";
    zone.removeAttribute("data-filled");
    if (file) api.send(new Uint8Array(await file.arrayBuffer()), file.name);
  });
  const receive = nearbySwitch(api, "receive", "cee-nearby-receive", el("span", { className: "ui-switch-text" }, [t("nearby.receive.switch"), el("span", { className: "ui-switch-hint", textContent: t("nearby.receive.hint") })]));
  receive.setAttribute("data-end", "");
  const section = el("section", { className: "cee-settings cee-midi", id: "cee-nearby" }, [
    el("h2", { id: "cee-nearby-heading", textContent: t("nearby.title") }),
    el("p", { className: "muted", textContent: t("nearby.intro") }),
    zone,
    receive,
  ]);
  section.setAttribute("aria-labelledby", "cee-nearby-heading");
  return section;
}
