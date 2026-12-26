/**
 * The Recordings page: the Electribe's sound over the USB cable to listen to and to record (usb-sound.mjs), and below it the takes on
 * this computer or phone (recordings-source.mjs), to play here and to delete. Only where the app reads that sound, elsewhere the entry stays
 * one to come (subnav.mjs).
 */
import { el } from "./fields.mjs";
import { iconButton, twoClickDelete } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { toast } from "./toast.mjs";
import { number } from "../../src/text.mjs";
import { recordingsSource } from "./recordings-source.mjs";
import { clock, faultsOf, usbSoundPanel } from "./usb-sound.mjs";

const megabytes = bytes => `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;

/** `openPage` opens this page. */
export function recordingsPage(root, { openPage }) {
  const { invoke } = globalThis.__TAURI__.core;
  const source = recordingsSource(invoke);
  let takes = null;
  let busy = false;
  /** The one take held in memory after "Anhören", `{ name, url, player }`. The player stays the same while the list is drawn anew, so it keeps running. */
  let open = null;

  const list = el("ul", { className: "ui-card-grid", id: "cee-rec-list" });
  const folder = source.openFolder && el("button", { type: "button", className: "btn", id: "cee-rec-folder", onclick: () => busyWith(() => source.openFolder()) }, [icon("folder"), t("recordings.usb.folder")]);
  const sound = usbSoundPanel(invoke, { onRecorded: load, openPage });
  const kept = el("section", { className: "ui-section", id: "cee-rec-kept", hidden: true }, [
    el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", textContent: t("recordings.usb.kept") }), el("div", { className: "ui-section-actions" }, folder ? [folder] : [])]),
    list,
  ]);
  root.replaceChildren(sound.node);
  root.after(kept);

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

  async function listen(take) {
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
    const at = takes.indexOf(take);
    const gone = await busyWith(async () => { await source.remove(take); return true; });
    if (!gone) return;
    if (open?.name === take.name) forget();
    takes = takes.filter(other => other !== take);
    render();
    // the keyboard goes on with the next one
    (list.children[Math.min(at, takes.length - 1)]?.querySelector('[data-action="trash"]') ?? root.querySelector("button"))?.focus({ preventScroll: true });
  }

  function card(take) {
    const play = el("button", { type: "button", className: "btn", disabled: busy, onclick: () => listen(take) }, [icon("play"), t("recordings.play")]);
    play.setAttribute("aria-label", `${t("recordings.play")}: ${take.name}`);
    play.dataset.action = "play";
    const save = source.save && iconButton("", "download", `${t("common.save")}: ${take.name}`);
    if (save) {
      save.disabled = busy;
      save.dataset.action = "save";
      save.onclick = () => busyWith(() => source.save(take));
    }
    const drop = twoClickDelete(t("recordings.delete", take), t("recordings.delete.sure", take), () => remove(take));
    drop.disabled = busy;
    drop.dataset.action = "trash";
    const player = open?.name === take.name ? open.player : null;
    const meta = [t("recordings.length", { time: clock(take.info.seconds) }), megabytes(take.size)].join(", ");
    const node = el("li", { className: "ui-card ui-card--static" }, [
      el("h3", { className: "ui-break", textContent: take.name.replace(/\.wav$/i, "") }),
      ...[meta, faultsOf(take.name).join(" ")].filter(Boolean).map(textContent => el("p", { textContent })),
      player,
      el("div", { className: "actions" }, [player ? null : play, save, drop].filter(Boolean)),
    ].filter(Boolean));
    node.dataset.take = take.name;
    return node;
  }

  function render() {
    if (folder) folder.disabled = busy;
    kept.hidden = !takes?.length;
    list.replaceChildren(...(takes ?? []).map(card));
  }

  render();
  return {
    listenSwitch: sound.listenSwitch,
    mute: sound.mute,
    /** The page is open or not. The sound goes on without it. */
    async select(shown) {
      const opened = shown && !sound.shown;
      await sound.select(shown);
      if (opened) await load();
    },
  };
}
