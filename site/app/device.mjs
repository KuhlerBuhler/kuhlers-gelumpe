/**
 * The device panel: connect over MIDI, show what the device said, and
 * why it may only be read when that is the case.
 */
import { el } from "./fields.mjs";
import { stateText } from "./state.mjs";
import { toast } from "./toast.mjs";
import { createMidiTransport } from "./midi.mjs";
import { DeviceSession, electribePorts, newCarry, panelRefusal } from "../../src/session.mjs";
import { t } from "./i18n.mjs";
import { createAutoConnect } from "./auto-connect.mjs";
import { createSilenceCheck } from "./silence-check.mjs";

/**
 * `usb`, `auto` and `diagnose`: the USB watch, whether to connect by itself, and how to open the MIDI report.
 * `onLink`: whether a session runs, at once when that changes. `onReal`: true when a real Electribe is connected, false
 * when it is gone again or a try to connect ended without one (the navbar's switch "Echtes Gerät" follows it).
 */
export function devicePanel(root, { onSession, emulator = () => null, probe, view = () => null, usb = null, auto = () => false, diagnose = () => {}, onLink = () => {}, onReal = () => {} }) {
  let session = null;
  const midi = createMidiTransport(window);
  let connection = 0;
  window.addEventListener("pagehide", () => { connection++; session?.lost(); midi.dispose().catch(() => {}); });
  // What went wrong survives a reconnect: one carry per port name.
  const carries = new Map();
  const status = el("div", { className: "cee-device-status ui-sr-only", role: "status" });
  const decide = el("div", { className: "cee-decide", id: "cee-decide", role: "alert", hidden: true });
  const facts = el("dl", { className: "cee-facts" });
  const choose = el("div", { className: "ui-field", hidden: true });
  const emuButton = el("button", { type: "button", className: "btn", id: "cee-connect-emu", textContent: t("device.connectEmu"), hidden: true });
  const rehearseState = el("p", { className: "ui-sr-only", id: "cee-rehearse-state", "aria-live": "polite" });
  const ledNote = el("p", { className: "ui-sr-only", id: "cee-led-note", "aria-live": "polite" });
  const displayNote = el("p", { className: "ui-sr-only", id: "cee-display-note", "aria-live": "polite" });
  const log = el("ul", { className: "ui-list cee-log" });
  /** Only screen readers read the line; on the page it is the toast, nothing stands above the device. */
  const say = (tone, word, text) => {
    mark(tone, word, text);
    toast(text, ["error", "warn", "ok"].includes(tone) ? tone : "info");
  };
  /** The line alone, for a state the USB icon, the switch or the start page shows. */
  const mark = (tone, word, text) => {
    status.hidden = false;
    status.replaceChildren(stateText(tone, word), el("span", { textContent: ` ${text}` }));
  };
  const clear = () => { status.hidden = true; status.replaceChildren(); };

  /** The switch "Echtes Gerät" in the navbar connects and disconnects; here only whether a session runs. */
  const linked = () => !!session && !session.sender.disconnected;
  function sync() {
    onLink(linked());
  }
  let autoConnect = null;

  function fact(term, value) {
    facts.append(el("dt", { textContent: term }), el("dd", {}, value));
  }

  function showDevice(d) {
    facts.replaceChildren();
    fact(t("device.fact.channel"), String(d.channel + 1));
    fact(t("device.fact.version"), `${d.version[0]}.${d.version[1]}`);
    fact(t("device.fact.state"), d.versionKnown ? stateText("ok", t("device.fact.known")) : stateText("warn", t("device.fact.unknown")));
    fact(t("device.fact.ram"), d.ram === "blech" ? stateText("ok", t("device.fact.ram.blech", { max: d.blech.maxBlock })) : d.ram === "hacktribe" ? stateText("ok", t("device.fact.ram.hacktribe")) : stateText("error", t("device.fact.ram.none")));
    if (d.sampler && !d.ram) {
      mark("warn", t("device.state.limited"), t("device.say.noPatch"));
    } else if (!d.versionKnown) {
      say("warn", t("device.state.readOnly"), t("device.say.unknownVersion"));
    } else if (d.build === "stock") {
      mark("ok", t("device.state.connected"), t("device.say.stock"));
    } else if (!d.ram) {
      mark("warn", t("device.state.limited"), t("device.say.noRam"));
    } else {
      mark("ok", t("device.state.connected"), t("device.say.ready"));
    }
  }

  function showDecision() {
    const p = session?.pending;
    if (!session?.blocked) { decide.hidden = true; decide.replaceChildren(); return; }
    const restore = el("button", { type: "button", className: "btn cee-primary", id: "cee-decide-restore", textContent: t("device.decide.restore"), disabled: !p });
    const keep = el("button", { type: "button", className: "btn", id: "cee-decide-keep", textContent: t("device.decide.keep") });
    const act = async choice => {
      restore.disabled = keep.disabled = true;
      try {
        const res = await session.resolve(choice);
        toast(res.ok ? (choice === "restore" ? t("device.decide.restored") : t("device.decide.kept")) : t("device.decide.failed", { error: res.error.message }), res.ok ? "ok" : "error");
      } catch (e) { toast(e.message, "error"); }
      restore.disabled = keep.disabled = false;
      if (!session.blocked) setTimeout(showDecision, 0);
    };
    restore.addEventListener("click", () => act("restore"));
    keep.addEventListener("click", () => act("keep"));
    decide.replaceChildren(
      el("h3", { textContent: t("device.decide.title") }),
      el("p", { className: "ui-break", textContent: session.blocked }),
      p?.now ? el("p", {}, [stateText("warn", t("device.decide.readBack")), ` ${p.now.text}`]) : null,
      el("div", { className: "actions" }, [restore, keep]),
    );
    decide.hidden = false;
  }

  /** For a real device: an emulator session that tries every edit first (plan 5.1, 5.2). */
  async function attachRehearsal() {
    const s = session;
    if (!s) return;
    const emu = emulator();
    if (s.port === emu) { rehearseState.textContent = ""; return; }
    s.requireRehearsal = true;
    if (!emu?.running) {
      s.rehearseOn(null);
      if (!view()?.firmware) {
        rehearseState.textContent = t("device.rehearse.noFirmware");
        return;
      }
      rehearseState.textContent = t("device.rehearse.starting");
      startRehearsal();
      return;
    }
    try {
      // Its own history: device undo takes back the probe's last edit, never one made on the emulator directly.
      // The terminal rehearses on the same session, so the two never take the port from each other.
      const tries = await probe();
      if (session !== s) return;    // disconnected meanwhile
      tries.history.length = 0;
      s.rehearseOn(tries);
      rehearseState.textContent = t("device.rehearse.on");
    } catch (e) {
      if (session !== s) return;
      s.rehearseOn(null);
      // Korg's original firmware in the emulator is a normal state: nobody asked for a probe here, so no toast.
      if (e.unsupported) { rehearseState.textContent = e.message; return; }
      rehearseState.textContent = t("device.rehearse.failed", { error: e.message });
      toast(rehearseState.textContent, "error");
    }
  }

  /**
   * Switches the emulator on behind the drawing, which keeps showing the real device, and attaches the probe once
   * the firmware has booted. Nothing goes to the device until then. Why the start failed, the emulator says itself.
   */
  let starting = null;
  const BOOT_WAIT_MS = 90_000;
  // One start for whichever real session is there once it has booted, also one that reconnected meanwhile.
  function startRehearsal() {
    starting ??= (async () => {
      try {
        await view().powerOn();
        const until = Date.now() + BOOT_WAIT_MS;
        while (!emulator()?.running && session && Date.now() < until) await new Promise(r => setTimeout(r, 250));
        if (!emulator()?.running) throw new Error(t("emu.power.failed"));
      } catch (e) {
        if (session) rehearseState.textContent = t("device.rehearse.failed", { error: e.message });
        return;
      } finally {
        starting = null;
      }
      await attachRehearsal();
    })();
  }

  /** "ok", "failed", or "skip" when another connection came in between. `quiet`: a failure leaves the toast to the caller. */
  async function connectPort(port, { quiet = false } = {}) {
    const attempt = ++connection;
    const previous = session;
    session = null;
    if (previous && previous.port !== emulator()) previous.lost();
    if (previous) sync();
    let candidate;
    try {
      if (previous && previous.port !== emulator()) {
        const closed = await midi.closePort(previous.port);
        if (closed?.state === "quarantined") throw new Error(t("midi.quarantinedShort"));
      }
      if (attempt !== connection) return "skip";
      if (port === emulator()) {
        candidate = await probe();
      } else {
        await midi.openPort(port);
        if (attempt !== connection) { await midi.closePort(port); return "skip"; }
        if (!carries.has(port.name)) carries.set(port.name, newCarry());
        candidate = new DeviceSession({ port, carry: carries.get(port.name) });
        await candidate.connect();
      }
      if (attempt !== connection) { candidate.lost(); await midi.closePort(port); return "skip"; }
      session = candidate;
      // The switch turns now, not once the rehearsal is attached, which can take as long as the emulator boots.
      sync();
      if (port !== emulator()) onReal(true);
      showDevice(session.device);
      await attachRehearsal();
      if (attempt !== connection) return "skip";
      showDecision();
      view()?.external(port !== emulator(), !!session.device?.ram, steering(session));
      onSession(session);
      return "ok";
    } catch (e) {
      candidate?.lost();
      const closed = port !== emulator() ? await midi.closePort(port, { refresh: false }).catch(() => null) : null;
      if (attempt !== connection) return "skip";
      view()?.external(false);
      if (!quiet) say("error", t("device.state.noAnswer"), closed?.state === "quarantined"
        ? t("device.noAnswer.quarantined", { error: e.message })
        : t("device.noAnswer", { error: e.message }));
      session = null;
      sync();
      onSession(null);
      if (port !== emulator()) onReal(false);
      return "failed";
    }
  }

  /**
   * Whether the emulator's drawing can steer the real device of `s`: its keys, pads, knobs and touchpad then go to the device
   * (DeviceSession.panel). Without RAM access or on a blue Electribe with a BLECHTRIBE from before the keys it says why instead; a firmware without the runtime's
   * remote is only found on the first press, and that press says so.
   */
  function steering(s) {
    const why = panelRefusal(s.device);
    if (why) return { why: t(why) };
    return { steer: cmd => s.panel(cmd).finally(mirrorNow) };
  }

  /** Ends the connection to a real device or to the emulator; always possible, also while a request is in flight. `note` follows the message. */
  async function disconnect({ note = "" } = {}) {
    connection++;
    const lost = session;
    if (!lost) return false;
    session = null;
    const real = lost.port !== emulator();
    let closed = null;
    if (real) {
      lost.lost();
      closed = await midi.closePort(lost.port, { refresh: false }).catch(() => null);
    }
    view()?.external(false);
    rehearseState.textContent = "";
    decide.hidden = true;
    decide.replaceChildren();
    facts.replaceChildren();
    seen = false;
    sync();
    onSession(null);
    const text = closed?.state === "quarantined"
      ? t("device.disconnected.quarantined")
      : real ? t("device.disconnected") : t("device.disconnected.emu");
    (note || closed?.state === "quarantined" ? say : mark)("neutral", t("device.state.disconnected"), note ? `${text} ${note}` : text);
    if (real) onReal(false);
    return true;
  }

  /**
   * Connects to the one Electribe on the cable without a word on the way; a toast comes only with the session.
   * Never while a session runs, real or on the emulator, so nothing in flight is cut off; with several devices the
   * choice stays with the person.
   */
  async function connectQuietly() {
    if ((session && !session.sender.disconnected) || !midi.supported) return "skip";
    let access;
    try { access = await midi.requestAccess(); } catch { return "failed"; }
    if (session && !session.sender.disconnected) return "skip";
    watchPorts(access);
    const ports = electribePorts(access);
    if (ports.length !== 1) return "skip";
    choose.hidden = true;
    choose.replaceChildren();
    return connectPort(ports[0], { quiet: true });
  }

  /** A port of the session that goes away ends it. */
  function watchPorts(access) {
    access.onstatechange = e => {
      if (session && e.port.state === "disconnected" && (e.port === session.port.out || e.port === session.port.in)) {
        unplugged(e);
      }
    };
  }

  let ended = null;
  function unplugged({ quarantined = false, message = "" } = {}) {
    const lost = ended = session;
    connection++;
    lost.lost();
    midi.closePort(lost.port, { refresh: false }).catch(() => {});
    sync();
    onSession(lost);
    view()?.external(false);
    onReal(false);
    say("error", t("device.state.disconnected"), t(quarantined ? "device.unplugged.quarantined" : "device.unplugged", { detail: message ? ` (${message})` : "" }));
  }

  /** The device of `s` stopped answering: its port is closed and opened once. Still silent, the session ends and the auto-connect waits for it. */
  async function revive(s) {
    let access;
    try { access = await midi.requestAccess(); } catch { return; }
    if (session !== s) return;
    const ports = electribePorts(access);
    const port = ports.find(p => p.name === s.port.name) ?? (ports.length === 1 ? ports[0] : null);
    if (!port) { unplugged(); return; }
    watchPorts(access);
    if (await connectPort(port, { quiet: true }) !== "failed") return;
    usb?.setSilent();
    say("error", t("device.state.noAnswer"), t(auto() ? "device.silentAuto" : "device.silent"));
  }
  const checkSilence = createSilenceCheck({
    // An unplugged session stays for what the pages still show of it. With Web MIDI its port object turns "connected" again on the next plug-in.
    session: () => (session && session !== ended && session.port !== emulator() && session.port.out.state !== "disconnected" ? session : null),
    revive,
    hidden: () => document.hidden,
  });
  setInterval(checkSilence, 2000);

  /** The switch was turned on: connect, asking for MIDI first when needed. Ending without a device turns it off again. */
  async function connect() {
    autoConnect?.manualConnect();
    if (!midi.supported) {
      say("error", t("device.state.impossible"), t(window.__GELUMPE_MOBILE ? "device.noMidiMobile" : "device.noMidi"));
      onReal(false);
      return;
    }
    let access;
    try {
      access = await midi.requestAccess();
    } catch (e) {
      say("error", t("device.state.impossible"), midi.native
        ? t("device.midiFailed", { error: e.message ?? e })
        : t("device.midiDenied"));
      onReal(false);
      return;
    }
    watchPorts(access);
    const ports = electribePorts(access);
    choose.hidden = true;
    choose.replaceChildren();
    if (!ports.length) {
      say("warn", t("device.state.notFound"), t(window.__GELUMPE_MOBILE ? "device.notFoundMobile" : "device.notFound"));
      onReal(false);
      return;
    }
    if (ports.length > 1) {
      const select = el("select", { className: "select", id: "cee-port" });
      select.append(el("option", { value: "", textContent: t("device.pick"), disabled: true, selected: true }));
      ports.forEach((p, i) => select.append(el("option", { value: String(i), textContent: p.name })));
      select.addEventListener("change", () => connectPort(ports[Number(select.value)]));
      choose.replaceChildren(el("label", { className: "ui-field-label", htmlFor: "cee-port", textContent: t("device.several") }), select);
      choose.hidden = false;
      return;
    }
    await connectPort(ports[0]);
  }

  /**
   * Plan 5.3: a real device's display (data/map/screen.mjs), LEDs (src/leds.mjs) and knobs (src/inputs.mjs), read from
   * RAM into the drawing. One loop, one read after the other, so the LED read cannot take every turn of the display read (about 180 ms against
   * 110 ms on the emulator); the pause between reads leaves the line to actions that wait for the session.
   */
  const MIRROR_GAP_MS = 40;
  const MIRROR_IDLE_MS = 250;
  const MIRROR_RETRY_MS = 1000;
  const LEDS_EVERY_MS = 250;
  let mirroring = false, mirrorTimer = 0, mirrorAgain = false, mirrorFor = null;
  let shownBytes = null, shownLeds = "", displayFails = 0, ledFails = 0, ledsOffFor = null, ledsAt = 0, ledsLast = false;
  let inputFails = 0, inputsOffFor = null;
  function mirrorSoon(ms) {
    clearTimeout(mirrorTimer);
    mirrorTimer = setTimeout(mirror, ms);
  }
  /** An input went to the device: read its display at once (or right after the read in flight). */
  function mirrorNow() {
    if (mirroring) mirrorAgain = true;
    else mirrorSoon(0);
  }
  async function mirror() {
    const s = session;
    if (s !== mirrorFor) {
      mirrorFor = s;
      shownBytes = null;
      shownLeds = "";
      displayFails = ledFails = inputFails = 0;
      ledsOffFor = inputsOffFor = null;
      ledNote.textContent = displayNote.textContent = "";
    }
    if (!s || s.port === emulator() || !s.device?.ram) return mirrorSoon(MIRROR_IDLE_MS);
    if (s.busy || s.reserved || (document.hidden && !view()?.followed)) return mirrorSoon(MIRROR_GAP_MS);
    mirroring = true;
    mirrorAgain = false;
    let wait = MIRROR_GAP_MS;
    try {
      // The queue's few bytes come with every turn, so a knob turned on the device moves in the drawing at once.
      if (s !== inputsOffFor) {
        await showInputs(s);
        // An action that waited for this read gets the line before the next one; without the turn it is refused as busy.
        await new Promise(r => setTimeout(r));
      }
      if (s !== session || s.busy || s.reserved) return;
      // After an LED read the display always comes next, however long that read took.
      ledsLast = !ledsLast && s !== ledsOffFor && Date.now() - ledsAt >= LEDS_EVERY_MS;
      if (ledsLast) {
        ledsAt = Date.now();
        await showLeds(s);
      } else if (!(await showDisplay(s))) wait = MIRROR_RETRY_MS;
    } finally {
      mirroring = false;
      mirrorSoon(mirrorAgain ? 0 : wait);
    }
  }
  /** False when the read failed; the third failure in a row says why the drawing stands still. */
  async function showDisplay(s) {
    try {
      const bytes = await s.readDisplay();
      if (s !== session) return true;
      if (!shownBytes || bytes.length !== shownBytes.length || bytes.some((b, i) => b !== shownBytes[i])) view()?.drawBytes(bytes);
      shownBytes = bytes;
      displayFails = 0;
      displayNote.textContent = "";
      return true;
    } catch (e) {
      if (s === session && ++displayFails === 3) {
        displayNote.textContent = t("device.displayFailed", { error: e.message });
        toast(displayNote.textContent, "error");
      }
      return false;
    }
  }
  /** After the third failure in a row the drawing's knobs stand still for this connection; display and LEDs go on. */
  async function showInputs(s) {
    try {
      const knobs = await s.readInputs();
      if (s === session) view()?.turnKnobs(knobs);
      inputFails = 0;
    } catch (e) {
      if (s === session && ++inputFails === 3) {
        inputsOffFor = s;
        console.warn(e);
      }
    }
  }
  async function showLeds(s) {
    try {
      const leds = await s.readLeds();
      if (s !== session) return;
      const key = JSON.stringify(leds);
      if (key !== shownLeds) view()?.drawLeds(leds);
      shownLeds = key;
      ledFails = 0;
    } catch (e) {
      if (s === session && ++ledFails === 3) {
        ledsOffFor = s;
        ledNote.textContent = t("device.ledsFailed", { error: e.message });
        toast(ledNote.textContent, "error");
      }
    }
  }
  mirrorSoon(MIRROR_IDLE_MS);

  /** Detection lists ports without opening them; browser permission is never requested here. */
  let seen = false;
  async function detect() {
    if (session || document.hidden || !midi.supported || (!midi.granted && !navigator.permissions)) return;
    try {
      if (!midi.granted && (await navigator.permissions.query({ name: "midi", sysex: true })).state !== "granted") return;
      const found = electribePorts(await midi.requestAccess()).length > 0;
      if (found === seen || session) return;
      seen = found;
      if (found && !auto()) say("neutral", t("device.state.found"), t("device.found"));
      else clear();
    } catch {}
  }
  setInterval(detect, 4000);

  emuButton.addEventListener("click", () => {
    const port = emulator();
    if (!port?.running) {
      say("warn", t("device.state.emuOff"), t("device.emuOff"));
      return;
    }
    port.ondisconnect = () => {
      if (session?.port !== port) return;
      session.lost();
      sync();
      say("error", t("device.state.disconnected"), t("device.emuGone"));
      // Once the emulator runs again, the same port connects again, unless another connection came in between.
      const lost = session;
      const back = setInterval(() => {
        if (session !== lost) clearInterval(back);
        else if (port.running) { clearInterval(back); connectPort(port); }
      }, 1000);
    };
    connectPort(port);
  });
  autoConnect = usb ? createAutoConnect({ usb, attempt: connectQuietly, enabled: auto, toast, diagnose }) : null;
  clear();
  sync();
  root.replaceChildren(
    el("div", { className: "actions" }, [emuButton]),
    rehearseState,
    ledNote,
    displayNote,
    choose,
    status,
    decide,
    el("div", { hidden: true }, [facts, log]),
  );

  return {
    get session() { return session; },
    /** The same as the button in this area: connect to the running emulator. */
    connectEmulator: () => emuButton.click(),
    /** The switch "Echtes Gerät" was turned on: connect to the Electribe on the cable, unless one is connected already. */
    chosen: () => (linked() && session.port !== emulator() ? onReal(true) : connect()),
    /** The page or the emulator changed: connecting by itself may be wanted now. */
    wake: () => autoConnect?.wake(),
    disconnect,
    /** The switch was turned off: a real device's session ends (its display mirror, LEDs and inputs with it); the emulator's own stays. */
    leaveReal: () => (session && session.port !== emulator() ? disconnect() : false),
    showDecision,
    /** A firmware came in: a real device still waiting for its rehearsal gets it now. */
    firmwareChanged() {
      if (session && session.port !== emulator() && !session.rehearsal && !emulator()?.running) attachRehearsal();
    },
    log(text, tone = "neutral") {
      log.prepend(el("li", { className: "ui-row" }, [stateText(tone, t({ ok: "device.log.ok", warn: "device.log.warn", error: "common.error", neutral: "device.log.info" }[tone])), el("span", { textContent: ` ${text}` })]));
    },
  };
}
