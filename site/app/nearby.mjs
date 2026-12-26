/**
 * Files from one GELUMPE app straight to another over Bluetooth (src-tauri/src/nearby/). The dialog belongs to the whole app: it opens over
 * every page when somebody sends a file here. The app side keeps the state; while there is something to see, it is read again and again.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { showJob, size } from "./job.mjs";
import { t } from "./i18n.mjs";

const toast = toastFor("app");
const READ_MS = 400;
const WISH = "cee.nearby.receive";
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
    return supported ? nearby(invoke, !scope.__GELUMPE_MOBILE) : null;
  } catch { return null; }
}

function nearby(invoke, desktop) {
  const listeners = new Set();
  let state = { found: null, receiving: false, transfer: null };
  let file = null;                   // what is to be sent: { bytes, name }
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

  function drawChoice() {
    const devices = state.found ?? [];
    const rows = devices.map(device => el("li", {}, el("button", { type: "button", className: "ui-row", onclick: () => sendTo(device) }, [
      el("span", { className: "ui-row-icon" }, [icon("bluetooth")]),
      el("span", { className: "ui-row-text" }, el("span", { className: "ui-row-title", textContent: device.name || t("nearby.unnamed") })),
    ])));
    show(t("nearby.send"), [
      what({ name: file.name, bytes: file.bytes.length }),
      rows.length ? el("ul", { className: "ui-list", id: "cee-nearby-devices" }, rows) : null,
      trouble ? el("p", { className: "cee-note", role: "alert", textContent: reason(trouble) }) : el("p", { className: "muted", role: "status", textContent: t(rows.length ? "nearby.searching.more" : "nearby.searching") }),
    ], trouble ? [button("cee-nearby-again", t("nearby.again"), look, true)] : []);
  }

  function drawTransfer(transfer) {
    const { sends, code, name, size: bytes, why } = transfer;
    const peer = transfer.peer || chosen || t("nearby.unnamed");
    const heading = t(sends ? "nearby.send" : "nearby.receive");
    const cancel = button("cee-nearby-cancel", t("common.cancel"), end);
    step = null;
    if (transfer.step === "connecting") show(heading, [el("p", { role: "status", textContent: t("nearby.connecting", { peer }) })], [cancel]);
    if (transfer.step === "code") {
      if (sends) show(heading, [line(t("nearby.code.ask", { peer })), digits(code)], [button("cee-nearby-no", t("nearby.code.no"), () => answer(false)), button("cee-nearby-yes", t("nearby.code.yes"), () => answer(true), true)]);
      else show(heading, [line(t("nearby.knock", { peer })), code && digits(code)], [button("cee-nearby-no", t("nearby.decline"), () => answer(false))]);
    }
    if (transfer.step === "waiting") show(heading, [el("p", { role: "status", textContent: t("nearby.waiting", { peer }) }), code && digits(code)], [cancel]);
    if (transfer.step === "offer") show(heading, [line(t("nearby.offer", { peer })), what({ name, bytes }), code && line(t("nearby.offer.code", { peer })), code && digits(code)], [button("cee-nearby-no", t("nearby.decline"), () => answer(false)), button("cee-nearby-yes", t("nearby.accept"), () => answer(true), true)]);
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
    if (transfer.step === "failed") show(t(sends ? "nearby.failed" : "nearby.failed.receive"), [el("p", { role: "alert", textContent: reason(why, peer) })], [
      button("cee-nearby-done", t("common.close"), end),
      sends && file && button("cee-nearby-again", t("nearby.again"), again, true),
    ]);
  }

  function draw() {
    const { transfer } = state;
    const seen = transfer ? { ...transfer, done: 0 } : file ? [state.found, trouble] : null;
    // Only a real change draws anew: the focus and a half-pressed button stay.
    const now = JSON.stringify(seen);
    if (now !== drawn) {
      drawn = now;
      if (transfer) drawTransfer(transfer);
      else if (file) drawChoice();
    }
    if (transfer?.step === "moving") step?.(transfer.done, transfer.size);
    if (seen && !dialog.open) window.ui?.openDialog ? window.ui.openDialog(dialog) : dialog.showModal();
    if (!seen && dialog.open) dialog.close();
  }

  async function read() {
    clearTimeout(timer);
    try { state = await invoke("nearby_state"); } catch { /* read again */ }
    draw();
    for (const listener of listeners) listener(state);
    clearTimeout(timer);
    if (file || state.receiving || state.transfer) timer = setTimeout(read, READ_MS);
  }

  async function look() {
    trouble = null;
    draw();
    try { await invoke("nearby_look", { on: true }); } catch (e) { trouble = String(e?.message ?? e); }
    // Closed while the system asked for the permission: nobody waits for devices any more.
    if (!file) await invoke("nearby_look", { on: false });
    await read();
  }

  async function sendTo(device) {
    chosen = device.name;
    const headers = { "x-file-name": encodeURIComponent(file.name), "x-nearby-id": device.id };
    try { await invoke("nearby_send", file.bytes, { headers }); } catch (e) { toast(reason(String(e?.message ?? e), device.name), "error"); }
    await read();
  }

  /** Back to the list of devices with the same file. */
  async function again() {
    await invoke("nearby_close");
    await look();
  }

  /** Calls off what runs; the app side then says so. Otherwise the dialog closes. */
  async function end() {
    const active = running(state.transfer);
    await invoke("nearby_close");
    if (!active) {
      if (file) { file = null; void invoke("nearby_look", { on: false }).catch(() => {}); }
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
    /** Lets others send here, or stops it; the wish outlives the app. Gives whether they can now. */
    async receive(on) {
      localStorage.setItem(WISH, on ? "1" : "");
      try { await invoke("nearby_receive", { on }); } catch (e) {
        localStorage.removeItem(WISH);
        toast(reason(String(e?.message ?? e)), "error");
      }
      await read();
      return state.receiving;
    },
    /** Takes up what was switched on the last time. */
    start() { if (localStorage.getItem(WISH)) void this.receive(true); },
    /** `listener(state)` after every reading. */
    watch(listener) { listeners.add(listener); listener(state); },
  };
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

export function nearbyPage(root, api) {
  const toggle = el("input", { type: "checkbox", role: "switch", id: "cee-nearby-receive" });
  toggle.addEventListener("change", async () => {
    toggle.disabled = true;
    toggle.checked = await api.receive(toggle.checked);
    toggle.disabled = false;
  });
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
  root.replaceChildren(
    el("p", { textContent: t("nearby.intro") }),
    zone,
    el("label", { className: "ui-switch" }, [toggle, el("span", { className: "ui-switch-track", ariaHidden: "true" }), el("span", { className: "ui-switch-text" }, [t("nearby.receive.switch"), el("span", { className: "ui-switch-hint", textContent: t("nearby.receive.hint") })])]),
  );
  api.watch(state => { if (!toggle.disabled) toggle.checked = state.receiving; });
}
