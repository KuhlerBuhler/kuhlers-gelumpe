/** The window that writes a catalog to the Electribe, a card or the emulator, in place of the samples that are there. */
import { planReplace } from "../../src/sample-catalog.mjs";
import { BLUE_MAX, blueLoad, parseSampleFile } from "../../src/sample-file.mjs";
import { freeName } from "./catalog-add.mjs";
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { PLACE_SYMBOL, jobDialog, wayButtons } from "./job-dialog.mjs";
import { sayWritten, writePlan } from "./sound-save.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
const text = textContent => el("p", { className: "ui-dialog-text", textContent });

/**
 * @param {{ catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, places: () => Promise<import("./sample-places.mjs").SamplePlace[]>, samples: { pending: Function, written: Function },
 *   restart: () => (() => Promise<void>)|null }} options samples: the list, which may show the file that is written
 * @returns {(catalog: import("./catalogs.mjs").Catalog) => Promise<void>}
 */
export function catalogWriter({ catalogs, places, samples, restart }) {
  return async function write({ id, name, patterns }) {
    const job = jobDialog({ id: "cee-write", title: t("catalogs.write"), toast });
    let there = null;
    let after = async () => {};
    const button = (textContent, onclick, props = {}) => el("button", { type: "button", className: "btn", textContent, onclick, ...props });
    const show = () => job.page([!there ? null : there.length ? wayButtons(there.map(place => [place.kind, PLACE_SYMBOL[place.kind], place.name, () => void into(place)])) : text(t("catalogs.write.none"))]);

    async function into(place) {
      if (samples.pending(place.root)) { toast(t("sounds.pending", { place: place.name }), "info"); return; }
      const release = place.reserve();
      job.dialog.addEventListener("close", release, { once: true });
      const back = () => { job.dialog.removeEventListener("close", release); release(); show(); };
      const state = await job.run(t("editor.reading", { place: place.name }), step => place.open(step));
      if (!state) { back(); return; }
      const bytes = await catalogs.read(id);
      const { samples: mine } = parseSampleFile(bytes);
      const load = place.blue ? blueLoad(mine) : null;
      const stays = !patterns ? null : place.blue !== null && patterns.blue !== place.blue ? "catalogs.write.otherPatterns" : place.patterns ? null : "catalogs.write.noCard";
      const keep = el("input", { type: "checkbox", id: "cee-write-keep", checked: true });
      job.page([
        text(state.parsed.samples.length ? t("catalogs.write.text", { count: state.parsed.samples.length }) : t("catalogs.write.first")),
        load?.skip.size ? text(t("sounds.blue", { loaded: load.loaded, count: mine.length, max: BLUE_MAX })) : null,
        stays && text(t(stays, { name: patterns.name })),
        state.parsed.samples.length ? el("label", { className: "cee-check" }, [keep, el("span", { textContent: t("catalogs.write.keep") })]) : null,
      ], [button(t("patcher.back"), back), button(t("sampleset.device.confirm.label"), () => void go(), { id: "cee-write-go", className: "btn cee-primary" })]);

      async function go() {
        if (state.parsed.samples.length && keep.checked) {
          const stop = new AbortController();
          const kept = await job.run(t("catalogs.write.keeping"), async step => {
            const now = await place.whole(state, { step, signal: stop.signal, audio: await catalogs.knownAudio() });
            const day = new Intl.DateTimeFormat(locale(), { dateStyle: "short" }).format(Date.now());
            return catalogs.store({ name: freeName(await catalogs.list(), t("sounds.set", { name: place.name, day })) }, now, { step, signal: stop.signal });
          }, stop);
          if (kept === undefined) { back(); return; }
        }
        const plan = await job.run(t("sounds.building"), () => planReplace(state.header, state.parsed, bytes, sample => place.crc(state, sample)));
        if (!plan || !await writePlan({ place, state, plan, run: job.run, samples })) { back(); return; }
        const wrote = patterns && !stays && await job.run(t("catalogs.write.patterns"), async step => { await place.patterns(patterns.name, await catalogs.patternsOf(id), step); return true; });
        after = () => sayWritten({ place, restart, done: t("sounds.written", { count: mine.length, place: place.name, restart: t("sampleset.restart") }), ask: t("sounds.restart.text", { name }) });
        if (!wrote) { job.dialog.close(); return; }
        job.page([text(t("catalogs.write.import", { name: patterns.name }))], [button(t("common.close"), () => job.dialog.close(), { className: "btn cee-primary" })]);
      }
    }
    show();
    const closed = job.open();
    there = await places();
    if (!job.dialog.querySelector(".ui-job")) show();
    await closed;
    await after();
  };
}
