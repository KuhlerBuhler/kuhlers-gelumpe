/** The page Katalog: the person's own sounds to hear, name, edit and pass on. */
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { iconButton } from "./controls.mjs";
import { size } from "./job.mjs";
import { soundPlayer } from "./playback.mjs";
import { decodeFile, RATE } from "./sample-editor-page.mjs";
import { secondsText } from "./sound-save.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
const day = when => new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }).format(when);

/**
 * @param {HTMLElement} root
 * @param {{ sounds: ReturnType<import("./my-sounds.mjs").mySounds>, save: ReturnType<import("./sound-save.mjs").soundSaver>,
 *   edit: (file?: File, bpm?: number|null) => void }} options edit: opens the editor, with a sound or without
 */
export function soundCatalogPage(root, { sounds, save, edit }) {
  let shown = false;
  const cards = new Map();
  const list = el("ul", { className: "ui-card-grid cee-sample-ai-list", id: "cee-sounds-list" });
  const none = el("div", { id: "cee-sounds-none", hidden: true });
  const used = el("span", { className: "ui-section-meta", id: "cee-sounds-size" });
  root.replaceChildren(el("div", { className: "cee-sec" }, [
    el("div", { className: "ui-section-head" }, [el("h1", { className: "cee-home-title", textContent: t("plugins.page.catalog") }), used]),
    none, list,
  ]));

  function card(sound) {
    const attempt = work => async () => { try { await work(); } catch (e) { toast(e?.message ?? String(e), "error"); } };
    const file = async () => new File([await sounds.read(sound.id)], `${sound.name}.wav`, { type: "audio/wav" });
    const player = soundPlayer({ name: sound.name, seconds: sound.seconds, load: async () => (await file()).arrayBuffer(), onError: e => toast(e?.message ?? String(e), "error") });
    const open = el("button", { type: "button", className: "btn", textContent: t("common.edit"), onclick: attempt(async () => { const wav = await file(); player.stop(); edit(wav, sound.bpm); }) });
    const pass = el("button", { type: "button", className: "btn", textContent: t("catalog.pass"), onclick: attempt(async () => {
      player.stop();
      const channels = await decodeFile(await file());
      await save({ rate: RATE, own: false, parts: [{ id: "all", label: "", name: sound.name, frames: channels[0].length, channels: channels.length, sound: () => channels }] });
    }) });
    const rename = iconButton("", "pencil", t("card.rename.title", { name: sound.name }));
    rename.addEventListener("click", attempt(async () => {
      const name = (await window.ui.prompt({ title: t("card.rename.title", { name: sound.name }), label: t("sampleset.col.name"), value: sound.name, confirmLabel: t("card.rename.confirm") }))?.trim();
      if (name && name !== sound.name) await sounds.rename(sound.id, name);
    }));
    const drop = iconButton("", "trash", t("ai.delete", { name: sound.name }));
    drop.addEventListener("click", attempt(async () => {
      if (!await window.ui.confirm({ title: t("ai.remove.title", { name: sound.name }), danger: true, confirmLabel: t("ai.remove") })) return;
      player.stop();
      await sounds.remove(sound.id);
    }));
    const node = el("li", { className: "ui-card cee-sample-ai-card" }, [
      el("p", { className: "cee-sample-ai-text", title: sound.name, textContent: sound.name }),
      player.node,
      el("p", { className: "muted", textContent: [day(sound.created), secondsText(sound.seconds), sound.bpm ? `${Math.round(sound.bpm)} BPM` : null].filter(Boolean).join(" · ") }),
      el("div", { className: "actions" }, [open, pass, rename, drop]),
    ]);
    return { node, name: sound.name, stop: player.stop };
  }

  async function show() {
    let all;
    try { all = await sounds.list(); } catch (e) { toast(e?.message ?? String(e), "error"); return; }
    // A card whose sound is as it was stays, so one that plays goes on.
    for (const [id, own] of cards) if (all.find(sound => sound.id === id)?.name !== own.name) { own.stop(); own.node.remove(); cards.delete(id); }
    for (const sound of all) if (!cards.has(sound.id)) cards.set(sound.id, card(sound));
    all.forEach((sound, i) => { const { node } = cards.get(sound.id); if (list.children[i] !== node) list.insertBefore(node, list.children[i] ?? null); });
    used.textContent = all.length ? size(all.reduce((sum, sound) => sum + sound.bytes, 0)) : "";
    none.hidden = all.length > 0;
    if (!all.length) window.ui?.state(none, { text: t("catalog.none"), action: { label: t("catalog.open"), onClick: () => edit() } });
  }
  sounds.listen(() => { if (shown) void show(); });

  return {
    select(on) {
      if (on === shown) return;
      shown = on;
      if (on) void show(); else for (const { stop } of cards.values()) stop();
    },
  };
}
