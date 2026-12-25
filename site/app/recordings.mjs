/**
 * The Recordings page: the Electribe's sound over the USB cable to listen to and to record (usb-sound.mjs), and below it the takes on
 * this computer (recordings-source.mjs), to play here and to delete. Only where the app reads that sound, elsewhere the entry stays
 * one to come (subnav.mjs).
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { toast } from "./toast.mjs";
import { number } from "../../src/text.mjs";
import { computerSource } from "./recordings-source.mjs";
import { clock, faultsOf, usbSoundPanel } from "./usb-sound.mjs";

const megabytes = bytes => `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;

export function recordingsPage(root) {
  const { invoke } = globalThis.__TAURI__.core;
  const source = computerSource(invoke);
  let takes = null;
  let busy = false;
  /** The one take held in memory after "Anhören", `{ name, url, player }`. The player stays the same while the list is drawn anew, so it keeps running. */
  let open = null;

  const summary = el("p", { className: "muted", id: "cee-rec-summary", role: "status" });
  const list = el("ul", { className: "ui-list", id: "cee-rec-list", hidden: true });
  const folder = el("button", { type: "button", className: "btn", id: "cee-rec-folder", onclick: () => busyWith(() => source.openFolder()) }, [icon("folder"), t("recordings.usb.folder")]);
  const sound = usbSoundPanel(invoke, { onRecorded: load });
  root.replaceChildren(el("p", { textContent: t("recordings.usb.intro") }), ...sound.nodes, summary, list, el("div", { className: "actions" }, [folder]));

  function forget() {
    if (open) URL.revokeObjectURL(open.url);
    open = null;
  }

  /** Runs `work` with the buttons held; a thrown error becomes a toast. */
  async function busyWith(work) {
    busy = true;
    render();
    try { return await work(); }
    catch (e) {
      toast(e?.message ?? String(e), "error");
      return undefined;
    } finally {
      busy = false;
      render();
    }
  }

  async function load() {
    const found = await busyWith(() => source.list());
    if (!found) return;
    takes = found.filter(take => take.name !== sound.recording);
    if (open && !takes.some(take => take.name === open.name)) forget();
    render();
  }

  async function play(take) {
    const blob = await busyWith(() => source.read(take));
    if (!blob) return;
    forget();
    const url = URL.createObjectURL(blob);
    const player = el("audio", { className: "cee-rec-player", controls: true, src: url });
    player.setAttribute("aria-label", take.name);
    open = { name: take.name, url, player };
    render();
    player.focus();
    // a browser may refuse to start sound by itself after a long read; the player is there either way
    await player.play().catch(() => {});
  }

  async function remove(take) {
    const yes = await window.ui?.confirm({ title: t("recordings.delete.title", { name: take.name }), text: t("recordings.usb.deleteText"), confirmLabel: t("plugins.remove"), danger: true });
    if (!yes) return;
    const gone = await busyWith(async () => { await source.remove(take); return true; });
    if (!gone) return;
    if (open?.name === take.name) forget();
    takes = takes.filter(other => other !== take);
    render();
    toast(t("recordings.deleted", { name: take.name }), "ok");
  }

  function row(take) {
    const meta = [t("recordings.length", { time: clock(take.info.seconds) }), megabytes(take.size)].join(", ");
    const button = (label, name, run) => {
      const node = el("button", { type: "button", className: "btn", disabled: busy, onclick: () => run(take) }, [icon(name), label]);
      node.dataset.action = name;
      node.setAttribute("aria-label", `${label}: ${take.name}`);
      return node;
    };
    const player = open?.name === take.name ? open.player : null;
    const node = el("li", { className: "ui-row cee-rec-row" }, [
      el("span", { className: "ui-row-text" }, [
        el("span", { className: "ui-row-title", textContent: take.name }),
        ...[meta, ...faultsOf(take.name)].map(textContent => el("span", { className: "ui-row-meta", textContent })),
      ]),
      el("div", { className: "ui-row-actions" }, [
        player ? null : button(t("recordings.play"), "play", play),
        button(t("plugins.remove"), "trash", remove),
      ].filter(Boolean)),
      player,
    ].filter(Boolean));
    node.dataset.take = take.name;
    return node;
  }

  function render() {
    folder.disabled = busy;
    folder.hidden = list.hidden = !takes?.length;
    list.replaceChildren(...(takes ?? []).map(row));
    summary.textContent = !takes ? "" : !takes.length ? t("recordings.usb.empty") : t("recordings.usb.count", { count: takes.length });
  }

  render();
  return {
    /** The page is open or not. The sound goes on without it. */
    async select(shown) {
      const opened = shown && !sound.shown;
      await sound.select(shown);
      if (opened) await load();
    },
  };
}
