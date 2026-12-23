/**
 * The Recordings page: the takes of the native recording (SD:Recordings/REC0001.WAV and up) from the connected Electribe over USB or
 * from its card in this computer (recordings-source.mjs). A take can be played here, saved, and deleted where the source can.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { stateText } from "./state.mjs";
import { toast } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { number } from "../../src/text.mjs";
import { takeInfo } from "../../src/recordings.mjs";
import { cardSource, deviceSource } from "./recordings-source.mjs";

const megabytes = bytes => `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;
export const clock = seconds => {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

export function recordingsPage(root, { device = null } = {}) {
  let source = null;
  let takes = null;
  let busy = false;
  /** The one take held in memory after "Anhören", `{ number, blob, url }`: saving it then needs no second read. */
  let open = null;

  const fromDevice = el("button", { type: "button", className: "btn cee-primary", id: "cee-rec-device", onclick: () => show(async () => deviceSource(session())) }, [icon("usb"), t("sampleset.device.read")]);
  const fromCard = el("button", { type: "button", className: "btn", id: "cee-rec-card", hidden: !!globalThis.__GELUMPE_MOBILE, onclick: () => show(() => cardSource()) }, [icon("folder"), t("recordings.card.open")]);
  const summary = el("p", { className: "muted", id: "cee-rec-summary", role: "status" });
  const job = el("div", { className: "ui-job", id: "cee-rec-job", hidden: true });
  const list = el("ul", { className: "ui-list", id: "cee-rec-list", hidden: true });
  root.replaceChildren(el("p", { textContent: t("recordings.intro") }), el("div", { className: "actions" }, [fromDevice, fromCard]), job, summary, list);

  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);

  function forget() {
    if (open) URL.revokeObjectURL(open.url);
    open = null;
  }

  function progress(name, stop) {
    const bar = el("div", { className: "ui-progress", role: "progressbar" });
    const meta = el("span", { className: "ui-job-meta" });
    const cancel = el("div", { className: "ui-job-actions" }, [el("button", { type: "button", className: "btn", id: "cee-rec-cancel", textContent: t("common.cancel"), onclick: () => stop.abort() })]);
    job.replaceChildren(el("div", { className: "ui-job-head" }, [el("span", { className: "ui-job-name", textContent: name }), cancel]), bar, meta);
    job.hidden = false;
    const began = performance.now();
    return (done, total) => {
      window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : 0, name);
      const sizes = { done: megabytes(done), total: megabytes(total) };
      meta.textContent = done ? t("recordings.step", { ...sizes, left: clock((performance.now() - began) / 1000 * (total - done) / done) }) : t("sampleset.device.downloadStep", sizes);
    };
  }

  /** Runs `work` with the buttons held and the device's session reserved; a thrown error becomes a toast. */
  async function busyWith(work, stop) {
    busy = true;
    render();
    const release = source?.kind === "card" ? () => {} : session()?.reserve({ wait: true }) ?? (() => {});
    try { return await work(); }
    catch (e) {
      if (stop?.signal.aborted) toast(t("common.aborted"), "info");
      else toast(e.message, "error");
      return undefined;
    } finally {
      release();
      job.hidden = true;
      job.replaceChildren();
      busy = false;
      render();
    }
  }

  async function show(choose) {
    if (busy) return;
    const before = source;
    let chosen;
    try { chosen = await choose(); } catch (e) { toast(e.message, "error"); return; }
    if (!chosen) return;
    source = chosen;
    const found = await busyWith(() => chosen.list());
    if (!found) { source = before; return; }
    forget();
    takes = found;
    render();
  }

  /** The bytes of a take: from memory when it was played, else read with a progress bar; undefined when that was stopped or failed. */
  async function bytesOf(take) {
    if (open?.number === take.number) return open.blob;
    const stop = new AbortController();
    const step = progress(t("recordings.loading", { name: take.name }), stop);
    return busyWith(() => source.read(take, step, stop.signal), stop);
  }

  async function play(take) {
    const blob = await bytesOf(take);
    if (!blob || open?.number === take.number) return;
    forget();
    open = { number: take.number, blob, url: URL.createObjectURL(blob) };
    render();
    const player = list.querySelector("audio");
    player?.focus();
    // a browser may refuse to start sound by itself after a long read; the player is there either way
    await player?.play().catch(() => {});
  }

  async function save(take) {
    const blob = await bytesOf(take);
    if (blob) await saveFile(blob, take.name, { type: "audio/wav" });
  }

  async function remove(take) {
    const yes = await window.ui?.confirm({ title: t("recordings.delete.title", { name: take.name }), text: t("recordings.delete.text"), confirmLabel: t("plugins.remove"), danger: true });
    if (!yes) return;
    const gone = await busyWith(async () => { await source.remove(take); return true; });
    if (!gone) return;
    if (open?.number === take.number) forget();
    takes = takes.filter(other => other !== take);
    render();
    toast(t("recordings.deleted", { name: take.name }), "ok");
  }

  function row(take) {
    const info = take.head && takeInfo(take.head, take.size);
    const meta = [info && t("recordings.length", { time: clock(info.seconds) }), info && t(info.channels === 2 ? "sampleset.stereo" : "sampleset.mono"), megabytes(take.size)].filter(Boolean).join(", ");
    const button = (label, name, run, extra = {}) => {
      const node = el("button", { type: "button", className: "btn", disabled: busy || (source.kind === "device" && !session()), onclick: () => run(take), ...extra }, [icon(name), label]);
      node.dataset.action = name;
      node.setAttribute("aria-label", `${label}: ${take.name}`);
      return node;
    };
    const player = open?.number === take.number ? el("audio", { className: "cee-rec-player", controls: true, src: open.url }) : null;
    player?.setAttribute("aria-label", take.name);
    const node = el("li", { className: "ui-row cee-rec-row" }, [
      el("span", { className: "ui-row-text" }, [
        el("span", { className: "ui-row-title", textContent: take.name }),
        el("span", { className: "ui-row-meta", textContent: meta }),
      ]),
      el("div", { className: "ui-row-actions" }, take.busy ? [stateText("warn", t("recordings.busy"))] : [
        player ? null : button(t("recordings.play"), "play", play),
        button(t("common.save"), "download", save),
        source.remove ? button(t("plugins.remove"), "trash", remove) : null,
      ].filter(Boolean)),
      player,
    ].filter(Boolean));
    node.dataset.take = take.number;
    return node;
  }

  function render() {
    fromDevice.disabled = busy || !session();
    fromCard.disabled = busy;
    list.hidden = !takes?.length;
    // the player keeps running while only the buttons change
    const playing = list.querySelector("audio");
    list.replaceChildren(...(takes ?? []).map(row));
    if (playing && open && playing.src === open.url) list.querySelector("audio")?.replaceWith(playing);
    summary.textContent = !takes ? "" : !takes.length ? t("recordings.empty") : t(source.kind === "device" ? "recordings.count.device" : "recordings.count.card", { count: takes.length, name: source.name });
  }

  render();
  return { sessionChanged: render };
}
