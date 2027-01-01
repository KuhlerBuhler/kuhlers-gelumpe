/**
 * The window that saves a sound: into a catalog, as a WAV, or straight into the
 * sample file of the Electribe, a card or the emulator, whatever is there.
 */
import { blueLoad, cleanSampleName, BLUE_MAX, FIRST_USER, LAST_USER, NAME_MAX, SAMPLE_MAX } from "../../src/sample-file.mjs";
import { itemFromWav, sampleEdits } from "../../src/sample-edits.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { number } from "../../src/text.mjs";
import { catalogChoice } from "./catalog-add.mjs";
import { segmented } from "./controls.mjs";
import { el } from "./fields.mjs";
import { PLACE_SYMBOL, dialogField as field, jobDialog, wayButtons } from "./job-dialog.mjs";
import { t } from "./i18n.mjs";
import { saveFile } from "./save-file.mjs";
import { toastFor } from "./toast.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";

const toast = toastFor("h:wavs");
const SKIP = { room: "sampleset.blue.skip.room", max: "sampleset.blue.skip.max" };
export const secondsText = value => `${number(value, { minimumFractionDigits: 1, maximumFractionDigits: value < 10 ? 2 : 1 })} s`;

/** The field for the name of a sample, as short as the Electribe takes it. */
const nameField = (id, name) => el("input", { className: "input", id, maxLength: NAME_MAX, value: cleanSampleName(name), spellcheck: false, autocomplete: "off" });

/** Writes a plan to a place with the progress in the window of `run`, and tells the Samples page. False when it failed. */
export async function writePlan({ place, state, plan, run, samples }) {
  const end = beginTransfer({ feature: "sample_set", route: place.kind === "device" ? "usb" : place.kind === "emulator" ? "emulator" : "sd" });
  const now = await run(t("editor.writing", { place: place.name }), step => place.write(state, plan, step));
  end(now ? "success" : "error");
  if (now) samples.written(place.root, now);
  return !!now;
}
/** Says that it was written; a running emulator is started anew after a question, it loads samples only then. */
export async function sayWritten({ place, restart, done, ask }) {
  const again = place.kind === "emulator" ? restart() : null;
  if (!again) toast(done, "ok");
  else if (await window.ui?.confirm({ title: t("editor.restart.title"), text: ask, confirmLabel: t("editor.restart.confirm") })) await again();
}

/**
 * @param {{ catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, samples: { holds: Function, addSound: Function }, openSamples: () => void }} options samples: the list, which may show the catalog with open changes
 */
export function catalogKeeper({ catalogs, samples, openSamples }) {
  /**
   * Puts one sound into a catalog and says how it went; `slot` is the sample it takes the place of.
   * @param {{ id: number, name: string }} to
   * @param {{ name: string, wav: Uint8Array, bpm?: number|null }} sound
   * @returns {Promise<boolean>} whether it is there
   */
  async function put(to, sound, slot) {
    if (samples.holds(to.id)) {
      samples.addSound(sound, slot);
      openSamples();
      toast(t("editor.pending"), "info");
      return true;
    }
    try {
      if (await catalogs.put(to.id, { ...sound, slot }) === null) throw new Error(t("sampleset.full", { first: FIRST_USER + 1, last: LAST_USER + 1 }));
      toast(t("editor.saved.sounds", { name: sound.name, catalog: to.name }), "ok");
      return true;
    } catch (e) {
      toast(t("editor.saved.failed", { error: e?.message ?? String(e) }), "error");
      return false;
    }
  }
  /** The window that asks for the name of a sound and its catalog. */
  async function ask(sound) {
    const job = jobDialog({ id: "cee-keep", title: t("catalogs.keep"), toast });
    const name = nameField("cee-keep-name", sound.name);
    const choice = await catalogChoice(catalogs);
    const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-keep-go", textContent: t("common.save"), onclick: async () => {
      go.disabled = true;
      if (await put(await choice.chosen(), { ...sound, name: cleanSampleName(name.value) || t("editor.unnamed") })) job.dialog.close(); else go.disabled = false;
    } });
    job.page([field(t("sampleset.col.name"), name, name.id), ...choice.nodes], [go]);
    await job.open();
  }
  return { put, ask };
}

/**
 * @typedef {{ id: string, label: string, name: string, frames: number, channels: number, sound: () => Float32Array[] }} Part what can be saved
 * @param {{ places: () => Promise<import("./sample-places.mjs").SamplePlace[]>, catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, keeper: ReturnType<typeof catalogKeeper>,
 *   samples: { pending: Function, written: Function, addSound: Function }, openSamples: () => void, restart: () => Promise<void>|null }} options
 *   restart: starts the emulator anew when it runs, else null
 */
export function soundSaver({ places, catalogs, keeper, samples, openSamples, restart }) {
  /**
   * @param {{ rate: number, parts: Part[], bpm?: number|null, over?: { catalog: number, title: string, slot: number, name: string }|null }} what the first part is the chosen one;
   *   over: the sample of a catalog it was made from
   * @returns {Promise<boolean>} whether it was saved
   */
  return function save({ rate, parts, bpm = null, over = null }) {
    let part = parts[0];
    let named = false;
    let saved = false;
    let there = [];

    const name = nameField("cee-save-name", part.name);
    name.addEventListener("input", () => { named = true; });
    const which = parts.length > 1 ? segmented("cee-save-part", parts.map(p => [p.id, p.label]), t("editor.save.part")) : null;
    const stereo = parts.some(p => p.channels > 1) ? segmented("cee-save-channels", [["2", t("sampleset.stereo")], ["1", t("sampleset.mono")]], t("editor.save.channels")) : null;
    const long = el("p", { className: "ui-dialog-text", id: "cee-save-long", hidden: true });
    const job = jobDialog({ id: "cee-save", title: t("common.save"), toast });
    const { dialog, run } = job;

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
      const ways = wayButtons([
        ...there.map(place => [place.kind, PLACE_SYMBOL[place.kind], place.name, () => void into(place), tooLong]),
        ...(over ? [["replace", "archive", t("sounds.replace", { name: over.name }), async () => { if (await keeper.put({ id: over.catalog, name: over.title }, { name: over.name, wav: wav(), bpm }, over.slot)) finish(); }]] : []),
        ["catalog", "archive", t("plugins.page.catalog"), () => void keep()],
        ["wav", "download", t("loop.save"), () => { saveFile(wav(), `${called().replace(/[\\/:*?"<>|]/g, "_")}.wav`, { type: "audio/wav", analytics: { feature: "samples" } }); finish(); }],
      ]);
      ways.id = "cee-save-ways";
      job.page([
        field(t("sampleset.col.name"), name, name.id),
        which && field(t("editor.save.part"), which.node),
        stereo && part.channels > 1 ? field(t("editor.save.channels"), stereo.node) : null,
        el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("editor.save.to") }), long, ways]),
      ]);
    }
    for (const input of which?.inputs ?? []) input.addEventListener("change", () => { part = parts.find(p => p.id === which.value()); if (!named) name.value = part.name; first(); input.focus(); });
    for (const input of stereo?.inputs ?? []) input.addEventListener("change", () => { first(); input.focus(); });

    /** The second page, for a catalog: which one. */
    async function keep() {
      const choice = await catalogChoice(catalogs);
      const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-save-go", textContent: t("common.save"), onclick: async () => {
        go.disabled = true;
        if (await keeper.put(await choice.chosen(), { name: called(), wav: wav(), bpm })) finish(); else go.disabled = false;
      } });
      job.page(choice.nodes, [el("button", { type: "button", className: "btn", textContent: t("patcher.back"), onclick: () => { first(); name.focus(); } }), go]);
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
        const said = { name: called(), slot: at + 1, restart: t("sampleset.restart") };
        if (!await writePlan({ place, state, plan, run, samples })) { back(); return; }
        finish();
        await sayWritten({ place, restart, done: t("editor.written", said), ask: t("editor.restart.text", said) });
      });
      job.page([field(t("sampleset.col.slot"), slot, slot.id), note], [el("button", { type: "button", className: "btn", textContent: t("patcher.back"), onclick: back }), go]);
      look();
      slot.focus();
    }

    first();
    const closed = job.open();
    void places().then(found => { there = found; if (dialog.querySelector("[data-way]")) first(); });
    return closed.then(() => saved);
  };
}
