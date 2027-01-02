/** The progress of one running step of a page (ui-job): its name, a stop button, the bar and a line below it. */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { number } from "../../src/text.mjs";

const round = (value, unit) => `${number(value, { maximumFractionDigits: 1 })} ${unit}`;
/** A number of bytes for people. */
export const size = bytes => (bytes >= 1 << 30 ? round(bytes / (1 << 30), "GB") : bytes >= 1 << 20 ? round(bytes / (1 << 20), "MB") : bytes >= 1024 ? round(bytes / 1024, "KB") : `${bytes} B`);

/**
 * Shows a step in `job`. Returns `step(done, total, line)`: `line` is what stands below the bar; without it the two are bytes, with the time
 * that is left.
 */
export function showJob(job, name, { id, cancel }) {
  job.hidden = false;
  const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
  bar.setAttribute("aria-valuemin", "0");
  bar.setAttribute("aria-valuemax", "100");
  const meta = el("span", { className: "ui-job-meta" });
  const stop = el("div", { className: "ui-job-actions" }, el("button", { type: "button", className: "btn", id, textContent: t("common.cancel"), onclick: cancel }));
  job.replaceChildren(el("div", { className: "ui-job-head" }, [el("span", { className: "ui-job-name", textContent: name }), stop]), bar, meta);
  const begun = performance.now();
  return (done, total, line) => {
    window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : 0, name);
    if (line !== undefined) { meta.textContent = line; return; }
    const passed = (performance.now() - begun) / 1000;
    const left = passed > 3 && done ? Math.ceil((passed / done) * (total - done)) : 0;
    const vars = { done: size(done), total: size(total) };
    meta.textContent = left > 90 ? t("card.stepMinutes", { ...vars, minutes: Math.ceil(left / 60) }) : left > 0 ? t("card.stepSeconds", { ...vars, seconds: left }) : t("card.step", vars);
  };
}
