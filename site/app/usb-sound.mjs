/**
 * The part of the Recordings page that plays and records the Electribe's sound over the USB cable. The app does the work
 * (src-tauri/src/sound.rs); this starts and stops it and says what it reports.
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { t } from "./i18n.mjs";
import { beginOperation } from "./analytics-transfer.mjs";

const toast = toastFor("app");
const RUNNING_MS = 100;              // how often the page asks while the sound runs: the level
const AWAY_MS = 1000;                // the same with another page open
const IDLE_MS = 2000;                // how often it looks whether an Electribe is there
const KEPT = 200;                    // recordings whose dropouts it remembers
const FAULTS = "cee.recordings.faults";
const UDEV = `echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="0944", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-gelumpe.rules`;
/** The app names what it could not do; anything else is the system's own words. */
const ERRORS = {
  "usb-none": "recordings.usb.none", "usb-off": "recordings.usb.off", "usb-busy": "recordings.usb.busy",
  "usb-permission": "recordings.usb.permission", "usb-denied": "recordings.usb.denied", "usb-output": "recordings.usb.noOutput",
};
const STATES = { 2: "recordings.usb.blocked", 3: "recordings.usb.noTap", 4: "recordings.usb.noAnswer" };

export const usbSound = () => (globalThis.__GELUMPE_APP ?? globalThis.__GELUMPE_MOBILE)?.usbSound === true;

export const clock = seconds => {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

export const recordingName = (now = new Date()) => {
  const two = n => String(n).padStart(2, "0");
  return `Electribe ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}-${two(now.getMinutes())}-${two(now.getSeconds())}.wav`;
};

/** The level as an ear takes it: 60 dB below full is empty. */
export const loudness = level => (level > 0 ? Math.max(0, Math.min(100, 100 + (20 * Math.log10(level)) / 0.6)) : 0);

/** What a recording lacks, as sentences: { gaps, lostFrames, pausedMs } of the app. */
export function faultLines({ gaps = 0, lostFrames = 0, pausedMs = 0 } = {}) {
  return [
    gaps ? t(lostFrames ? "recordings.usb.gapsLong" : "recordings.usb.gaps", { count: gaps, ms: Math.max(1, Math.round(lostFrames / 48)) }) : null,
    pausedMs ? t("recordings.usb.paused", { time: clock(Math.max(1, pausedMs / 1000)) }) : null,
  ].filter(Boolean);
}

/** What the recording `name` lacks, for its row in the list. */
export const faultsOf = name => faultLines(saved()[name]);

const saved = () => { try { return JSON.parse(localStorage.getItem(FAULTS)) ?? {}; } catch { return {}; } };

/**
 * `{ node, listenSwitch, mute(), select(shown), shown, recording }`: `node` is its card, `listenSwitch` is Hören once more as a row of the
 * emulator page's menu. `onRecorded` runs after a recording ended, `openPage` brings the card up for a command that stands only there.
 */
export function usbSoundPanel(invoke, { onRecorded, openPage }) {
  let shown = false;
  let busy = false;
  let now = null;
  let timer = null;

  const dot = el("span", { className: "status-dot danger", hidden: true });
  const title = el("h2", { className: "ui-card-title", id: "cee-recordings-title" });
  const source = el("p", { id: "cee-recordings-source", role: "status" });
  const faults = el("p", { id: "cee-recordings-faults" });
  const command = el("pre", { className: "ui-break", id: "cee-recordings-udev", hidden: true }, [el("code", { textContent: UDEV })]);
  const listen = el("button", { type: "button", className: "btn", id: "cee-recordings-listen" });
  const listenBox = el("input", { type: "checkbox", role: "switch", id: "cee-usb-listen" });
  const record = el("button", { type: "button", className: "btn", id: "cee-recordings-record" });
  const meter = el("div", { className: "ui-meter", id: "cee-recordings-level" });
  meter.dataset.size = "lg";
  const level = el("div", { className: "ui-field", hidden: true }, [el("span", { className: "ui-field-label", textContent: t("recordings.usb.level") }), meter]);
  const label = (button, glyph, key, tone) => {
    if (button.dataset.key === key) return;
    button.dataset.key = key;
    button.classList.toggle("cee-primary", tone === "cee-primary");
    button.classList.toggle("danger", tone === "danger");
    button.replaceChildren(icon(glyph), el("span", { textContent: t(key) }));
  };
  const put = (node, line) => {
    if (node.textContent !== line) node.textContent = line;
    node.hidden = !line;
  };

  function draw() {
    const running = !!now && (now.listening || !!now.recording);
    const ready = now?.device === "ready";
    label(listen, now?.listening ? "stop" : "headphones", now?.listening ? "recordings.usb.listenStop" : "recordings.usb.listen", now?.listening ? "" : "cee-primary");
    label(record, now?.recording ? "stop" : "rec", now?.recording ? "recordings.usb.recordStop" : "recordings.usb.record", now?.recording ? "danger" : "");
    listenBox.checked = !!now?.listening;
    listen.disabled = record.disabled = busy || !(ready || running);
    const missing = running ? STATES[now.state] : !now || ready ? null : now.device === "off" ? "recordings.usb.off" : "recordings.usb.none";
    put(source, missing ? t(missing) : "");
    dot.hidden = !now?.recording;
    put(title, now?.recording ? t("recordings.usb.time", { time: clock(now.length / 1000) }) : t("recordings.usb.title"));
    put(faults, now?.recording ? faultLines(now.faults).join(" ") : "");
    if (ready) command.hidden = command.hidden || running;
    level.hidden = !running;
    if (running) {
      const loud = loudness(now.level);
      window.ui?.setMeter(meter, loud, { label: t("recordings.usb.level"), tone: loud >= 99.5 ? "error" : loud >= 90 ? "warn" : "ok" });
    }
  }

  function failed(e) {
    const said = typeof e === "string" ? e : e?.message ?? String(e);
    command.hidden = said !== "usb-permission";
    if (!command.hidden && !shown) openPage();
    toast(ERRORS[said] ? messageText(ERRORS[said]) : messageText("recordings.usb.failed", { error: said }), "error");
  }

  let finishRecording = null;
  function recordResult(outcome, gaps) {
    finishRecording?.(outcome, gaps);
    finishRecording = null;
  }
  async function listenTo(on) {
    const finish = on ? beginOperation("usb_sound", "listen") : null;
    try {
      await invoke("sound_listen", { on });
      finish?.("success");
    } catch (e) { finish?.("error"); throw e; }
  }

  async function run(work) {
    if (busy) return;
    busy = true;
    draw();
    try { await work(); } catch (e) { failed(e); } finally { busy = false; await ask(); }
  }

  /** Keeps what the recording lacks beside its name: the WAV itself holds silence there, or nothing. */
  function keep(name, faults) {
    const all = Object.fromEntries(Object.entries(saved()).slice(-KEPT));
    if (faultLines(faults).length) all[name] = faults;
    try { localStorage.setItem(FAULTS, JSON.stringify(all)); } catch { /* the list then shows the file without it */ }
  }

  async function finished({ name, faults, error }) {
    recordResult(error ? "error" : "success", Math.min(65535, faults?.gaps ?? 0));
    keep(name, faults);
    if (error) toast(messageText("recordings.usb.failed", { error }), "error");
    else toast([t("recordings.usb.done", { name }), ...faultLines(faults)].join(" "), faultLines(faults).length ? "warn" : "ok");
    await onRecorded();
  }

  async function ask() {
    clearTimeout(timer);
    const before = now;
    try { now = await invoke("sound_state"); } catch (e) { if (before) failed(e); now = null; }
    if (now?.lost) {
      const { recording, faults, error } = now;
      now = { ...now, listening: false, recording: null };
      recordResult("error", Math.min(65535, faults?.gaps ?? 0));
      toast(messageText("recordings.usb.lost"), "error");
      if (recording) await finished({ name: recording, faults, error }).catch(failed);
    }
    draw();
    const running = !!now && (now.listening || !!now.recording);
    clearTimeout(timer);
    if (shown || running) timer = setTimeout(ask, running ? (shown ? RUNNING_MS : AWAY_MS) : IDLE_MS);
  }

  listen.addEventListener("click", () => run(() => listenTo(!now?.listening)));
  listenBox.addEventListener("change", () => {
    const on = listenBox.checked;
    if (busy) draw();
    else run(() => listenTo(on));
  });
  record.addEventListener("click", () => run(async () => {
    try {
      if (!now?.recording) {
        finishRecording = beginOperation("usb_sound", "record");
        await invoke("sound_record", { name: recordingName() });
        return;
      }
      const done = await invoke("sound_record_stop");
      now = { ...now, recording: null };
      if (done) await finished(done);
      else recordResult("unavailable");
    } catch (e) { recordResult("error"); throw e; }
  }));
  draw();
  ask();                             // the sound may still run from before a reload

  return {
    node: el("div", { className: "ui-card ui-card--static", id: "cee-recordings-sound" }, [
      el("div", { className: "ui-card-head" }, [dot, title]), source, command, level, faults, el("div", { className: "actions" }, [listen, record]),
    ]),
    listenSwitch: el("label", { className: "ui-switch cee-emu-row" }, [listenBox, el("span", { className: "ui-switch-track", ariaHidden: "true" }), t("recordings.usb.title")]),
    /** Hören off; a recording goes on. */
    async mute() { if (now?.listening) await run(() => invoke("sound_listen", { on: false })); },
    get shown() { return shown; },
    /** The name of the recording that runs, null without one. */
    get recording() { return now?.recording ?? null; },
    async select(open) {
      if (open === shown) return;
      shown = open;
      if (open) await ask();
    },
  };
}
