/** The sounds the Sample Generator made: a card for each, and the page that lists them all with a search. */
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { fill, growing, iconButton, twoClickDelete } from "./controls.mjs";
import { saveFile } from "./save-file.mjs";
import { aiError } from "./ai-client.mjs";
import { soundPlayer } from "./playback.mjs";

/** File systems take 255 bytes; this leaves room for any script. */
const NAME_LENGTH = 50;
const when = time => new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short" }).format(time);
/** What the user picked or wrote; `title` is what the model read. */
export const titleOf = sound => sound.name ?? sound.title;
const fileName = text => `${text.replace(/[\\/:*?"<>|\n\r\t]+/g, " ").trim().slice(0, NAME_LENGTH).trim()}.wav`;

/**
 * The cards in `host`. `again` takes a sound's description over, `more` makes more of it, `remove` deletes a sound, `toEditor` opens it in the
 * editor, `toCatalog` asks for a catalog and puts it in, `rest` is where the focus goes after the last one, `hold` runs before a card is taken away.
 */
export function soundCards(host, { client, toast, again, more, remove, toEditor, toCatalog, rest, hold = () => {} }) {
  const cards = new Map();

  function card(sound) {
    const title = titleOf(sound);
    const read = () => client.read("ai_result_read", { tool: "samples", id: sound.id, name: "sound" });
    const attempt = work => async () => { try { await work(); } catch (code) { toast(aiError(code), "error"); } };
    const save = iconButton("", "download", t("loop.save"));
    save.addEventListener("click", attempt(async () => saveFile(new Uint8Array(await read()), fileName(title), { type: "audio/wav", analytics: { feature: "samples" } })));
    const cut = iconButton("", "scissors", t("editor.open"));
    cut.addEventListener("click", attempt(async () => { const file = new File([await read()], fileName(title), { type: "audio/wav" }); player.stop(); toEditor(file); }));
    const keep = iconButton("", "archive", t("catalog.put", { name: t("soundai.sound") }));
    keep.addEventListener("click", attempt(async () => toCatalog({ name: title, wav: new Uint8Array(await read()) })));
    const edit = iconButton("", "pencil", t("soundai.again"));
    edit.addEventListener("click", () => again(sound));
    const others = iconButton("", "sparkles", t("soundai.more"));
    others.addEventListener("click", () => more(sound));
    const name = t("soundai.sound");
    const drop = twoClickDelete(t("ai.delete", { name }), t("ai.delete.sure", { name }), attempt(async () => {
      const at = [...host.children].indexOf(node);
      hold();
      const removal = remove(sound.id);
      const next = host.children[at] ?? host.lastElementChild;
      const target = [...cards.values()].find(entry => entry.node === next)?.drop ?? rest();
      target.focus({ preventScroll: true });
      await removal;
    }));
    const player = soundPlayer({ name: title, title, meta: when(sound.created), actions: [cut, keep, save, others, edit, drop], seconds: sound.seconds, load: read, onError: code => toast(aiError(code), "error") });
    const node = el("li", { className: "ui-card ui-card--static cee-sound" }, player.node);
    return { node, drop, stop: player.stop };
  }

  return {
    /** Cards that are there stay as they are, so a sound that plays goes on. */
    show(sounds) {
      for (const [id, { node, stop }] of cards) if (!sounds.some(sound => sound.id === id)) { stop(); node.remove(); cards.delete(id); }
      for (const sound of sounds) if (!cards.has(sound.id)) cards.set(sound.id, card(sound));
      fill(host, sounds.map(sound => cards.get(sound.id).node));
    },
    stop() { for (const { stop } of cards.values()) stop(); },
  };
}

/** The page of all sounds. `show(sounds)` draws it. */
export function soundsPage(root, options) {
  let all = [];
  const search = el("input", { type: "search", className: "input", id: "cee-sounds-search", placeholder: t("soundai.search"), ariaLabel: t("soundai.search"), spellcheck: false, autocomplete: "off", oninput: () => { more.reset(); draw(); } });
  const list = el("ul", { className: "ui-card-grid cee-sounds", id: "cee-sounds-list" });
  const none = el("p", { className: "muted", id: "cee-sounds-none", role: "status" });
  const title = el("h1", { className: "cee-home-title", tabIndex: -1, textContent: t("nav.generated") });
  const page = el("div", { className: "cee-sec" }, [title, search, list, none]);
  root.replaceChildren(page);
  /** Keeps the page's height and place, so the next trash can comes to lie under the mouse. */
  const hold = on => { page.style.minHeight = on ? `${page.offsetHeight}px` : ""; page.style.overflowAnchor = on ? "none" : ""; };
  page.addEventListener("pointermove", event => { if (!event.target.closest("#cee-sounds-list")) hold(false); });
  const cards = soundCards(list, { ...options, rest: () => (search.hidden ? title : search), hold: () => hold(true) });
  const more = growing(list, draw);

  function draw() {
    const words = search.value.trim().toLocaleLowerCase(locale()).split(/\s+/);
    const found = all.filter(sound => { const text = titleOf(sound).toLocaleLowerCase(locale()); return words.every(word => text.includes(word)); });
    cards.show(more.cut(found));
    search.hidden = !all.length;
    none.textContent = found.length ? "" : t(all.length ? "soundai.none" : "soundai.empty");
  }
  return {
    show(sounds) { all = sounds; draw(); },
    leave() { cards.stop(); hold(false); },
  };
}
