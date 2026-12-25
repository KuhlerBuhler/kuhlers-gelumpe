/**
 * Recordings: the Electribe's sound over the USB cable, to listen to and to record as WAV on this computer. The app does the
 * work (src-tauri/src/sound.rs); this page starts and stops it and says what it reports. Only where the app can do it
 * (__GELUMPE_APP.usbSound), elsewhere the entry stays one to come (subnav.mjs).
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { iconButton } from "./controls.mjs";
import { toastFor } from "./toast.mjs";
import { size } from "./job.mjs";
import { t } from "./i18n.mjs";

const toast = toastFor("app");
const RUNNING_MS = 100;              // how often the page asks while the sound runs: the level
const AWAY_MS = 1000;                // the same with another page open
const IDLE_MS = 2000;                // how often it looks whether an Electribe is there
const SURE_MS = 4000;                // how long the second press of the trash counts
const FAULTS = "cee.recordings.faults";
const UDEV = `echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="0944", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-gelumpe.rules`;
/** The app names what it could not do; anything else is the system's own words. */
const ERRORS = {
  "usb.none": "recordings.none", "usb.off": "recordings.off", "usb.busy": "recordings.busy",
  "usb.permission": "recordings.permission", "usb.output": "recordings.noOutput",
};
const STATES = { 2: "recordings.blocked", 3: "recordings.noTap", 4: "recordings.noAnswer" };

export const usbSound = () => globalThis.__GELUMPE_APP?.usbSound === true;

export const clock = ms => {
  const s = Math.floor(ms / 1000);
  const two = n => String(n).padStart(2, "0");
  return s < 3600 ? `${Math.floor(s / 60)}:${two(s % 60)}` : `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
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
    gaps ? t(lostFrames ? "recordings.gapsLong" : "recordings.gaps", { count: gaps, ms: Math.max(1, Math.round(lostFrames / 48)) }) : null,
    pausedMs ? t("recordings.paused", { time: clock(Math.max(1000, pausedMs)) }) : null,
  ].filter(Boolean);
}

const saved = () => { try { return JSON.parse(localStorage.getItem(FAULTS)) ?? {}; } catch { return {}; } };

export function recordingsPage(root) {
  const { invoke } = globalThis.__TAURI__.core;
  let shown = false;
  let busy = false;
  let now = null;
  let timer = null;
  let files = [];

  const source = el("p", { id: "cee-recordings-source", role: "status" });
  const command = el("pre", { className: "ui-break", id: "cee-recordings-udev", hidden: true }, [el("code", { textContent: UDEV })]);
  const listen = el("button", { type: "button", className: "btn", id: "cee-recordings-listen" });
  const record = el("button", { type: "button", className: "btn", id: "cee-recordings-record" });
  const meter = el("div", { className: "ui-meter", id: "cee-recordings-level" });
  const time = el("p", { id: "cee-recordings-time" });
  const list = el("ul", { className: "ui-list", id: "cee-recordings-list" });
  const empty = el("p", { id: "cee-recordings-empty", textContent: t("recordings.empty") });
  const folder = el("button", { type: "button", className: "btn", id: "cee-recordings-folder", onclick: () => run(() => invoke("recordings_open", { name: null })) }, [icon("folder"), el("span", { textContent: t("recordings.folder") })]);
  root.replaceChildren(
    el("p", { textContent: t("recordings.intro") }),
    source, command,
    el("div", { className: "actions" }, [listen, record]),
    meter, time,
    el("h2", { className: "cee-subtitle", textContent: t("recordings.list") }),
    empty, list,
    el("div", { className: "actions" }, [folder]),
  );

  const label = (button, glyph, key, on) => {
    if (button.dataset.key === key) return;
    button.dataset.key = key;
    button.classList.toggle("cee-primary", on);
    button.replaceChildren(icon(glyph), el("span", { textContent: t(key) }));
  };
  const put = (node, line) => { if (node.textContent !== line) node.textContent = line; };

  function draw() {
    const running = !!now && (now.listening || !!now.recording);
    const ready = now?.device === "ready";
    label(listen, now?.listening ? "stop" : "headphones", now?.listening ? "recordings.listenStop" : "recordings.listen", !now?.listening);
    label(record, now?.recording ? "stop" : "rec", now?.recording ? "recordings.recordStop" : "recordings.record", !!now?.recording);
    listen.disabled = record.disabled = busy || !(ready || running);
    put(source, !now ? "" : running ? t(STATES[now.state] ?? "recordings.running") : t(ready ? "recordings.ready" : now.device === "off" ? "recordings.off" : "recordings.none"));
    if (ready) command.hidden = command.hidden || running;
    meter.hidden = !running;
    if (running) window.ui?.setMeter(meter, loudness(now.level), { label: t("recordings.level"), warnAt: 90, errorAt: 99.5 });
    time.hidden = !now?.recording;
    if (now?.recording) put(time, [t("recordings.time", { time: clock(now.length) }), ...faultLines(now.faults)].join(" "));
  }

  function row(file) {
    const play = iconButton("", "play", t("recordings.play", { name: file.name }));
    play.removeAttribute("id");
    play.addEventListener("click", () => run(() => invoke("recordings_open", { name: file.name })));
    const remove = el("button", { type: "button", className: "btn icon" });
    let sure = null;
    const ask = on => {
      clearTimeout(sure);
      sure = on ? setTimeout(ask, SURE_MS, false) : null;
      const text = t(on ? "recordings.deleteSure" : "recordings.delete", { name: file.name });
      remove.classList.toggle("icon", !on);
      remove.replaceChildren(on ? el("span", { textContent: t("recordings.sure") }) : icon("trash"));
      remove.title = text;
      remove.setAttribute("aria-label", text);
    };
    ask(false);
    remove.addEventListener("click", () => {
      if (!sure) { ask(true); return; }
      ask(false);
      run(async () => { await invoke("recordings_delete", { name: file.name }); await look(); });
    });
    return el("li", { className: "ui-row" }, [
      el("span", { className: "ui-row-text" }, [
        el("strong", { className: "ui-row-title", textContent: file.name.replace(/\.wav$/i, "") }),
        ...[`${clock(file.length)}, ${size(file.bytes)}`, ...faultLines(saved()[file.name])].map(textContent => el("span", { className: "ui-row-meta", textContent })),
      ]),
      el("div", { className: "ui-row-actions" }, [play, remove]),
    ]);
  }

  async function look() {
    const found = await invoke("recordings_list");
    files = found.files.filter(f => f.name !== now?.recording);
    folder.title = found.folder;
    empty.hidden = files.length > 0;
    list.hidden = folder.hidden = !files.length;
    list.replaceChildren(...files.map(row));
  }

  function failed(e) {
    const said = typeof e === "string" ? e : e?.message ?? String(e);
    command.hidden = said !== "usb.permission";
    toast(ERRORS[said] ? t(ERRORS[said]) : t("recordings.failed", { error: said }), "error");
  }

  async function run(work) {
    if (busy) return;
    busy = true;
    draw();
    try { await work(); } catch (e) { failed(e); } finally { busy = false; await ask(); }
  }

  /** Keeps what the recording lacks beside its name: the WAV itself holds silence there, or nothing. */
  function keep(name, faults) {
    const all = Object.fromEntries(Object.entries(saved()).filter(([known]) => files.some(f => f.name === known)));
    if (faultLines(faults).length) all[name] = faults;
    try { localStorage.setItem(FAULTS, JSON.stringify(all)); } catch { /* the list then shows the file without it */ }
  }

  async function finished({ name, faults, error }) {
    keep(name, faults);
    if (error) toast(t("recordings.failed", { error }), "error");
    else toast([t("recordings.done", { name }), ...faultLines(faults)].join(" "), faultLines(faults).length ? "warn" : "ok");
    await look();
  }

  async function ask() {
    clearTimeout(timer);
    const before = now;
    try { now = await invoke("sound_state"); } catch (e) { if (before) failed(e); now = null; }
    if (now?.lost) {
      const { recording, faults, error } = now;
      now = { ...now, listening: false, recording: null };
      toast(t("recordings.lost"), "error");
      if (recording) await finished({ name: recording, faults, error }).catch(failed);
    }
    draw();
    const running = !!now && (now.listening || !!now.recording);
    clearTimeout(timer);
    if (shown || running) timer = setTimeout(ask, running ? (shown ? RUNNING_MS : AWAY_MS) : IDLE_MS);
  }

  listen.addEventListener("click", () => run(() => invoke("sound_listen", { on: !now?.listening })));
  record.addEventListener("click", () => run(async () => {
    if (!now?.recording) { await invoke("sound_record", { name: recordingName() }); return; }
    const done = await invoke("sound_record_stop");
    now = { ...now, recording: null };
    if (done) await finished(done);
  }));
  draw();

  return {
    /** The page is open or not. The sound goes on without it. */
    select(open) {
      if (open === shown) return;
      shown = open;
      if (open) { look().catch(failed); ask(); }
    },
  };
}
