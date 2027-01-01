/**
 * The window that saves a sound: into the catalog of own sounds, as a WAV, into the list of the Samples page, or straight into the
 * sample file of the Electribe, a card or the emulator, whatever is there.
 */
import { blueLoad, cleanSampleName, BLUE_MAX, FIRST_USER, LAST_USER, NAME_MAX, SAMPLE_MAX } from "../../src/sample-file.mjs";
import { itemFromWav, sampleEdits } from "../../src/sample-edits.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { number, text as messageText } from "../../src/text.mjs";
import { segmented } from "./controls.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { saveFile } from "./save-file.mjs";
import { toastFor } from "./toast.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";

const toast = toastFor("h:wavs");
const SYMBOL = { device: "usb", card: "sdCard", emulator: "chip" };
const SKIP = { room: "sampleset.blue.skip.room", max: "sampleset.blue.skip.max" };
export const secondsText = value => `${number(value, { minimumFractionDigits: 1, maximumFractionDigits: value < 10 ? 2 : 1 })} s`;

/**
 * @typedef {{ id: string, label: string, name: string, frames: number, channels: number, sound: () => Float32Array[] }} Part what can be saved
 * @param {{ places: () => Promise<import("./sample-places.mjs").SamplePlace[]>, sounds: ReturnType<import("./my-sounds.mjs").mySounds>,
 *   samples: { pending: Function, written: Function, addSound: Function }, openSamples: () => void, restart: () => Promise<void>|null }} options
 *   restart: starts the emulator anew when it runs, else null
 */
export function soundSaver({ places, sounds, samples, openSamples, restart }) {
  /**
   * @param {{ rate: number, parts: Part[], bpm?: number|null, own?: boolean }} what the first part is the chosen one; own: whether it can go into the catalog
   * @returns {Promise<boolean>} whether it was saved
   */
  return function save({ rate, parts, bpm = null, own = true }) {
    let part = parts[0];
    let named = false;
    let busy = false;
    let saved = false;
    let there = [];

    const name = el("input", { className: "input", id: "cee-save-name", maxLength: NAME_MAX, value: part.name, spellcheck: false, autocomplete: "off", oninput: () => { named = true; } });
    const which = parts.length > 1 ? segmented("cee-save-part", parts.map(p => [p.id, p.label]), t("editor.save.part")) : null;
    const stereo = parts.some(p => p.channels > 1) ? segmented("cee-save-channels", [["2", t("sampleset.stereo")], ["1", t("sampleset.mono")]], t("editor.save.channels")) : null;
    const long = el("p", { className: "ui-dialog-text", id: "cee-save-long", hidden: true });
    const ways = el("div", { className: "cee-card-acts", id: "cee-save-ways" });
    const field = (text, control, id) => el("div", { className: "ui-field" }, [el(id ? "label" : "span", { className: "ui-field-label", textContent: text, ...(id ? { htmlFor: id } : {}) }), control]);
    const body = el("div", { className: "ui-dialog-body" });
    const foot = el("footer", { className: "ui-dialog-foot", hidden: true });
    const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close"), ariaLabel: t("common.close"), onclick: () => dialog.close() }, [icon("x")]);
    const title = el("h2", { className: "ui-dialog-title", id: "cee-save-title", textContent: t("common.save") });
    const dialog = el("dialog", { className: "ui-dialog ui-dialog-narrow", id: "cee-save" }, [el("div", { className: "ui-dialog-box" }, [el("header", { className: "ui-dialog-head" }, [title, close]), body, foot])]);
    dialog.setAttribute("aria-labelledby", title.id);

    const channels = () => (stereo && part.channels > 1 ? Number(stereo.value()) : 1);
    const wav = () => {
      const sound = part.sound();
      return toWav16(channels() < sound.length ? [sound[0].map((x, i) => (x + sound[1][i]) / 2)] : sound, rate);
    };
    const called = () => cleanSampleName(name.value) || t("editor.unnamed");
    const finish = () => { saved = true; dialog.close(); };

    /** The first page: what is saved, and a button per way; a press on one goes on by itself. */
    function first() {
      const tooLong = part.frames * channels() * 2 > SAMPLE_MAX;
      long.hidden = !tooLong;
      long.textContent = tooLong ? t("editor.save.long", { max: secondsText(Math.floor(SAMPLE_MAX / 2 / channels() / rate)) }) : "";
      const way = (id, symbol, text, act, disabled = false) => {
        const b = el("button", { type: "button", className: "btn", disabled, onclick: act }, [icon(symbol), el("span", { textContent: text })]);
        b.dataset.way = id;
        return b;
      };
      ways.replaceChildren(...[
        ...there.map(place => way(place.kind, SYMBOL[place.kind], place.name, () => void into(place), tooLong)),
        own ? way("sounds", "archive", t("plugins.page.catalog"), () => void keep()) : null,
        way("samples", "layers", t("editor.to.samples"), () => { const file = { wav: wav(), name: called() }; finish(); openSamples(); samples.addSound(file); }, tooLong),
        way("wav", "download", t("loop.save"), () => { saveFile(wav(), `${called().replace(/[\\/:*?"<>|]/g, "_")}.wav`, { type: "audio/wav", analytics: { feature: "samples" } }); finish(); }),
      ].filter(Boolean));
      foot.hidden = true;
      body.replaceChildren(...[
        field(t("sampleset.col.name"), name, name.id),
        which && field(t("editor.save.part"), which.node),
        stereo && part.channels > 1 ? field(t("editor.save.channels"), stereo.node) : null,
        el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("editor.save.to") }), long, ways]),
      ].filter(Boolean));
    }
    for (const input of which?.inputs ?? []) input.addEventListener("change", () => { part = parts.find(p => p.id === which.value()); if (!named) name.value = part.name; first(); input.focus(); });
    for (const input of stereo?.inputs ?? []) input.addEventListener("change", () => { first(); input.focus(); });

    async function keep() {
      try {
        await sounds.add(wav(), { name: called(), seconds: part.frames / rate, channels: channels(), bpm });
        toast(t("editor.saved.sounds", { name: called() }), "ok");
        finish();
      } catch (e) { toast(messageText("editor.saved.failed", { error: e?.message ?? String(e) }), "error"); }
    }

    /** Runs `work(step)` with its progress in the window, which stays open meanwhile. Undefined when it failed. */
    async function run(text, work) {
      busy = true;
      dialog.dataset.uiStatic = "";
      close.hidden = foot.hidden = true;
      const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
      const line = el("span", { className: "ui-job-meta" });
      body.replaceChildren(el("div", { className: "ui-job" }, [el("div", { className: "ui-job-head" }, el("span", { className: "ui-job-name", textContent: text })), bar, line]));
      window.ui?.setProgress(bar, null, text);
      try { return await work((phase, done, total) => { line.textContent = phase; window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : null, text); }); }
      catch (e) { toast(e?.message ?? String(e), "error"); return undefined; }
      finally { busy = false; delete dialog.dataset.uiStatic; close.hidden = false; }
    }

    /** The second page, for a sample file: its slot. The file is read first, so the list is the one of now. */
    async function into(place) {
      if (samples.pending(place.root)) {
        const file = { wav: wav(), name: called() };
        finish();
        openSamples();
        samples.addSound(file);
        toast(t("editor.pending"), "info");
        return;
      }
      const release = place.reserve();
      dialog.addEventListener("close", release, { once: true });
      const back = () => { dialog.removeEventListener("close", release); release(); first(); name.focus(); };
      const state = await run(t("editor.reading", { place: place.name }), step => place.open(step));
      if (!state) { back(); return; }
      const bytes = wav();
      const taken = new Map(state.parsed.samples.map(s => [s.slot, s]));
      const free = Array.from({ length: LAST_USER - FIRST_USER + 1 }, (_, i) => FIRST_USER + i).filter(slot => !taken.has(slot));
      const used = [...taken.values()].filter(s => s.slot >= FIRST_USER && s.slot <= LAST_USER);
      const group = (label, rows) => (rows.length ? el("optgroup", { label }, rows.map(([slot, text]) => el("option", { value: String(slot), textContent: text }))) : null);
      const slot = el("select", { className: "select", id: "cee-save-slot" }, [
        group(t("editor.slot.free"), free.map(n => [n, t("editor.slot.at", { slot: n + 1 })])),
        group(t("card.replace.confirm"), used.map(s => [s.slot, `${s.slot + 1} ${s.name || t("sampleset.noName")}`])),
      ].filter(Boolean));
      const note = el("p", { className: "ui-dialog-text", id: "cee-save-note" });
      const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-save-go", textContent: t("sampleset.device.confirm.label") });
      let plan = null;
      /** What the pick means, said before anything is written. */
      const look = () => {
        const edits = sampleEdits(state.header, state.parsed);
        const at = Number(slot.value);
        try {
          edits.put([itemFromWav(bytes, at, called())]);
          plan = edits.plan();
        } catch (e) { note.textContent = e.message; go.disabled = true; return; }
        const skip = place.blue ? blueLoad(edits.items).skip.get(at) : undefined;
        go.disabled = !!skip;
        note.textContent = [
          skip ? t("editor.slot.blue", { reason: t(SKIP[skip] ?? "sampleset.blue.skip.format", { max: BLUE_MAX }) }) : null,
          !skip && place.slow(state, plan) ? t("editor.slot.rebuild") : null,
          skip ? null : t("sampleset.restart"),
        ].filter(Boolean).join(" ");
      };
      slot.addEventListener("change", look);
      go.addEventListener("click", async () => {
        const at = Number(slot.value);
        const end = beginTransfer({ feature: "sample_set", route: place.kind === "device" ? "usb" : place.kind === "emulator" ? "emulator" : "sd" });
        const now = await run(t("editor.writing", { place: place.name }), step => place.write(state, plan, step));
        end(now ? "success" : "error");
        if (!now) { back(); return; }
        samples.written(place.root, now);
        finish();
        const again = place.kind === "emulator" ? restart() : null;
        if (!again) { toast(t("editor.written", { name: called(), slot: at + 1, restart: t("sampleset.restart") }), "ok"); return; }
        if (await window.ui?.confirm({ title: t("editor.restart.title"), text: t("editor.restart.text", { name: called(), slot: at + 1 }), confirmLabel: t("editor.restart.confirm") })) await again();
      });
      body.replaceChildren(field(t("sampleset.col.slot"), slot, slot.id), note);
      foot.replaceChildren(el("button", { type: "button", className: "btn", textContent: t("patcher.back"), onclick: back }), go);
      foot.hidden = false;
      look();
      slot.focus();
    }

    first();
    dialog.addEventListener("cancel", e => { if (busy) e.preventDefault(); });
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
    void places().then(found => { there = found; if (dialog.open && ways.isConnected) first(); });
    return new Promise(answer => dialog.addEventListener("close", () => { dialog.remove(); answer(saved); }, { once: true }));
  };
}
