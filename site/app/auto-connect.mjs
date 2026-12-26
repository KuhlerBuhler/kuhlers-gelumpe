import { t } from "./i18n.mjs";

/**
 * Connects to the Electribe once the USB watch sees it, and again after a pull or a lost session. A failed series
 * says so three times at most, then waits until the device comes and goes again or the switch "Echtes Gerät" is turned on.
 * Turned off, the switch stops it through `enabled`, without touching the setting "Automatisch verbinden".
 *
 * `attempt` resolves "ok", "failed" or "skip" (nothing to do: a session runs, several devices, no ports).
 */
export function createAutoConnect({ usb, attempt, enabled = () => true, toast, diagnose, timers = globalThis, settle = 1500, retry = [3000, 6000], onChange = () => {} }) {
  let failures = 0;
  let stopped = false;
  let timer = null;
  let running = false;
  const cancel = () => { timers.clearTimeout(timer); timer = null; onChange(); };
  const schedule = ms => {
    cancel();
    if (stopped || !enabled()) return;
    timer = timers.setTimeout(run, ms);
    onChange();
  };
  const fresh = () => { failures = 0; stopped = false; };

  async function run() {
    timer = null;
    if (running || stopped || usb.state !== "present" || !enabled()) { onChange(); return; }
    running = true;
    onChange();
    let result;
    try { result = await attempt(); } catch { result = "failed"; } finally { running = false; onChange(); }
    if (result === "ok") { fresh(); return; }
    if (result !== "failed") return;
    failures++;
    if (failures === 1) toast(t("device.auto.retry"), "info");
    else if (failures === 2) toast(t("device.auto.still"), "info");
    else toast(t("device.auto.gaveUp"), "error", { action: { label: t("device.auto.diagnose"), run: diagnose }, help: "notfound" });
    if (failures < 3) schedule(retry[failures - 1]);
    else stopped = true;
  }

  usb.subscribe(state => {
    if (state === "present") schedule(settle);
    else if (state === "absent") { cancel(); fresh(); }
    else if (state === "connected") { cancel(); fresh(); }
    else cancel();
  });

  return {
    /** The switch "Echtes Gerät" connects by hand: a series that gave up starts anew. */
    manualConnect() { cancel(); fresh(); },
    get failures() { return failures; },
    /** An attempt runs or is due: the app is about to connect by itself. */
    get pending() { return running || timer !== null; },
  };
}
