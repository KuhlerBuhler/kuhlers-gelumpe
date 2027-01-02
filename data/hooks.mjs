/**
 * Call chains of firmware 2.02 with Hacktribe that code patches hook into
 * (docs/patcher.md, "Haken-Register"; src/hooks.mjs reads this).
 *
 * A chain lists the stages an event passes, upstream first; a stage groups
 * sites at the same point of the way. A hook on a site missing here is
 * refused. A stage with several sites can mean several entry paths to one
 * point (wheel, pad and MIDI all end in set_number), so ordering against an
 * upstream stage is conservative for it. Sources: the research notes
 * 2026-10-12-skript-laufzeit.md and 2026-10-12-patternwechsel.md, and the
 * two built patches.
 */
export const CHAINS = {
  // korg.audio (tools/patch/script_audio_service.s): CommandTask's call of its command handler, the service runs after it
  "command-task": [{ id: "task-service", sites: [0xC002A628] }],
  // IFX quiet (tools/patch/script_ifx_quiet.s): the note setup of a part notes the time of its last note; the second is the synth build's
  "part-note": [{ id: "note-setup", sites: [0xC0098604, 0xC0085B80] }],
  "start": [
    { id: "after-flash-mark", sites: [0xC00289D8, 0xC0025E48] },   // the second is the synth build's
    { id: "after-rescue-paths", sites: [0xC002ADAC] },
    { id: "card-mount", sites: [0xC002AE60] },
    { id: "flash-load", sites: [0xC002AE90] },                       // the load of the PCM from the flash (synth 0xC0028080)
    { id: "first-pattern", sites: [0xC002AF40] },
    { id: "before-sample-load", sites: [0xC0038D34] },
    { id: "sample-load", sites: [0xC0038D60, 0xC00366D4, 0xC00362FC, 0xC003635C] },
    { id: "after-sample-load", sites: [0xC0038D68] },
    { id: "after-native-initialization", sites: [0xC0028170] },
  ],
  "sample-errors": [
    { id: "loader-entry", sites: [0xC00364F0] },
    { id: "format-check", sites: [0xC0035FB4, 0xC0035FC4, 0xC0035FD4] },
    { id: "slot-refuse", sites: [0xC004EE0C, 0xC004EE50, 0xC004EE68] },
    { id: "result", sites: [0xC0036700] },
    { id: "done", sites: [0xC0036714] },
    { id: "window", sites: [0xC00630F0, 0xC0063144] },
    { id: "parser-entry", sites: [0xC0035B10] },
    { id: "parser-seek", sites: [0xC0035C74, 0xC0035C94, 0xC0035D68, 0xC0035DCC, 0xC0035DFC, 0xC00363C0] },
  ],
  "sample-swap": [
    { id: "sample-library-path", sites: [0xC0038D50] },
    { id: "loader-body", sites: [0xC00364F4] },
    { id: "loader-open", sites: [0xC0036510] },
    { id: "loader-close", sites: [0xC0036748] },
    { id: "loader-finish", sites: [0xC0036760] },
    { id: "loader-slot", sites: [0xC00366D8] },
    { id: "loader-parse", sites: [0xC00366FC] },
    { id: "parser-descriptor", sites: [0xC003621C] },
    { id: "work-buffer", sites: [0xC00369F0] },
    { id: "ui-frame", sites: [0xC00836F4] },
    { id: "command-dispatch", sites: [0xC002D684] },
    { id: "wav-import", sites: [0xC0038DE0] },
    { id: "sample-write", sites: [0xC0039708] },
    { id: "sample-delete", sites: [0xC00395B8] },
    { id: "sequence-switch", sites: [0xC005F1D4] },
    { id: "chain-switch", sites: [0xC0079A74] },
    { id: "part-update", sites: [0xC0099FFC] },
    { id: "part-bind", sites: [0xC0099D88] },
    { id: "osc-choice", sites: [0xC0040DB4] },
    { id: "sample-name", sites: [0xC00997CC] },
    { id: "import-destination-name", sites: [0xC006A2A4, 0xC006A2C4] },
    // SAMPLE EDIT's sample choice: its slot test where it may stop (tools/patch/sample_swap.py:PICK_SITES)
    { id: "sample-edit-choice", sites: [0xC007DF48, 0xC007DF80, 0xC007DFD4, 0xC007DFF0, 0xC007E048, 0xC007E518, 0xC007E7A8, 0xC007ECA8, 0xC007F228] },
    { id: "next-line", sites: [0xC0086DB4] },
    { id: "export-all-open", sites: [0xC0039FB0] },
    { id: "export-all-code", sites: [0xC0039FBC] },
    { id: "metadata-read", sites: [0xC0035B3C, 0xC0035BA4, 0xC0035C08, 0xC0035CF8, 0xC0035DA8,
      0xC0035DE8, 0xC0035E18] },
    { id: "memory-line", sites: [0xC008C698, 0xC008C6AC, 0xC008C6C4] },
  ],
  "sample-swap-mutations": [
    { id: "delete", sites: [0xC004E558] },
    { id: "reserve", sites: [0xC004EDF0] },
    { id: "start", sites: [0xC004E63C] },
    { id: "end", sites: [0xC004E710] },
    { id: "loop", sites: [0xC004E7E8] },
    { id: "rename", sites: [0xC004E8C8] },
    { id: "slice", sites: [0xC004E93C] },
    { id: "restore", sites: [0xC004EFF4] },
    { id: "tune-store", sites: [0xC007F9F0] },
    { id: "play-level-store", sites: [0xC007F94C] },
    { id: "tune-increment-store", sites: [0xC007F0EC] },
    { id: "play-level-increment-store", sites: [0xC007EFE8] },
    { id: "pcm-write-range", sites: [0xC00146B4] },
    { id: "pcm-short-read", sites: [0xC004EF58] },
    { id: "pcm-parser-write", sites: [0xC0036320, 0xC00363E4] },
  ],
  "sample-swap-native-dsp": [
    { id: "resource-acquire", sites: [
      0xC0012794, 0xC0012800, 0xC0012884, 0xC0012908, 0xC001298C, 0xC0012A0C,
      0xC0012A94, 0xC0012B14, 0xC0012B98, 0xC0012C10, 0xC0012C90, 0xC0012D18,
      0xC0012D9C, 0xC0012E20, 0xC0012EA4, 0xC0012F28, 0xC0012FAC, 0xC001302C,
      0xC001315C, 0xC001328C, 0xC0013310, 0xC0013544, 0xC0013778, 0xC00137FC,
      0xC00139B8, 0xC0013A38, 0xC0013ABC, 0xC0013B44, 0xC0013D50, 0xC0013DE8,
      0xC0014248, 0xC00142D4, 0xC0014348, 0xC00143B0, 0xC0014420,
    ] },
    { id: "native-polling", sites: [
      0xC0014650, 0xC0014710, 0xC00147C0, 0xC0014920, 0xC00149E0, 0xC00146F8,
      0xC00147A8, 0xC0014810, 0xC0014908, 0xC00149C8, 0xC0014A30,
    ] },
    { id: "resource-release", sites: [
      0xC00127A4, 0xC0012820, 0xC00128A8, 0xC0012928, 0xC00129AC, 0xC0012A30,
      0xC0012AB4, 0xC0012B38, 0xC0012BB4, 0xC0012C2C, 0xC0012CB8, 0xC0012D38,
      0xC0012DBC, 0xC0012E40, 0xC0012EC8, 0xC0012F48, 0xC0012FCC, 0xC00130F0,
      0xC0013220, 0xC00132AC, 0xC00134D8, 0xC001370C, 0xC0013794, 0xC0013948,
      0xC00139D8, 0xC0013A58, 0xC0013AE0, 0xC0013C98, 0xC0013D84, 0xC0013EE8,
      0xC0014274, 0xC00142F8, 0xC0014358, 0xC00143D4, 0xC0014438,
    ] },
  ],
  "sample-swap-native-sample": [
    { id: "capture-entry", sites: [0xC0082F1C, 0xC004F20C] },
    { id: "capture-stop", sites: [0xC0082DA8, 0xC0082DD8, 0xC0082E5C] },
    { id: "capture-finish", sites: [0xC004F128, 0xC004F15C] },
    { id: "export-entry", sites: [0xC0039CC4] },
    { id: "export-write", sites: [0xC0039B2C, 0xC0039C30] },
  ],
  "start-image": [{ id: "early-draw", sites: [0xC002AC38] }],
  "global-screen": [
    { id: "vtable-literal", sites: [0xC0064D3C] },
    { id: "page-count", sites: [0xC0064980, 0xC0064D04] },
    { id: "edit-slots", sites: [0xC0064C20, 0xC0064C28] },
  ],
  "key-dispatch": [
    { id: "input-filter", sites: [0xC002837C] },
    { id: "tap-handler", sites: [0xC0042CC0] },
    { id: "dispatcher", sites: [0xC00700D8] },
    { id: "screen-slots", sites: [0xC00E34A0, 0xC00E34B0] },
  ],
  "pattern-set": [
    { id: "input-filter", sites: [0xC002837C] },
    // wheel, pad and MIDI all end in set_number: the entries are one stage, set_number the next
    { id: "select", sites: [0xC006513C, 0xC006EDE4, 0xC006EE00] },
    { id: "set-number", sites: [0xC0081F50] },
    { id: "accepted-choice", sites: [0xC008205C] },
  ],
  "pattern-select": [{ id: "clamp", sites: [0xC0079DC8] }],
  "pattern-init": [{ id: "data-utility-init", sites: [0xC0036A34] }],
  // SOFTWARE UPDATE's f_read of SYSTEM.VSB (tools/patch/update_guard.py); the second of each is the synth build's
  "update-read": [
    { id: "version-header", sites: [0xC00309E0, 0xC002D7C8] },
    { id: "header", sites: [0xC003A968, 0xC003AD4C, 0xC00353B4, 0xC003579C] },
    { id: "image", sites: [0xC003A9FC, 0xC003AE24, 0xC0035448, 0xC0035874] },
  ],
  "stereo-pair": [
    { id: "osc-change", sites: [0xC00413EC] },
    { id: "part-mode", sites: [0xC007DE08] },
    { id: "voice-mode", sites: [0xC0099E2C] },
  ],
  "ht-osc": [
    { id: "slot-names", sites: [0xC004E354, 0xC004F5A8] },
    { id: "import-refusal", sites: [0xC00362A4] },
    { id: "osc-select", sites: [0xC0040D64] },
    { id: "voice-slot", sites: [0xC00997A4] },
    { id: "osc-edit", sites: [0xC00787DC, 0xC0078AB8, 0xC00802E0] },
  ],
  // egg-sample (tools/patch/egg_sample.py): on Hacktribe the voice's slot lookup lets 498 and 499 through (ht-osc does it on Korg's
  // build), on both EXPORT ALL SAMPLE leaves the egg's sample on 499 and DRAW WAVE's on 498 out of e2sSample.all, and IMPORT
  // SAMPLE's destination selector steps over sample 499
  "egg-sample": [{ id: "voice-slot", sites: [0xC00997A4] }, { id: "export-slot", sites: [0xC0039EE8, 0xC003A020] },
    { id: "import-destination", sites: [0xC006A25C] }],
  "sequence-end": [{ id: "pattern-number", sites: [0xC005F1C4] }],
  "stop-pending": [{ id: "apply-pending", sites: [0xC0081B5C] }],
  "pattern-label": [{ id: "next-view", sites: [0xC0086DC4] }],
  "info-line": [{ id: "label-flag", sites: [0xC008684C] }],
  // pattern-switch: the setter of a tempo widget (the tempo signal's slot); the status bar's BPM shows a browsed pattern's tempo
  "tempo-widget": [{ id: "setter-entry", sites: [0xC008463C] }],
  "part-mute-get": [{ id: "getter-entry", sites: [0xC0048CFC] }],
  "part-mute-pad": [{ id: "setter-call", sites: [0xC0060D34] }],
  "part-mute-shift": [{ id: "shift-read", sites: [0xC007042C] }],
  "stopped-sync": [{ id: "load-chosen", sites: [0xC0081E18] }],
  // pattern-switch (tools/patch/rec_chain.py): the chain step at the end of a sequence, the switch of the engine's recording,
  // and the end of a motion recording's pass
  "chain-step": [
    { id: "entry", sites: [0xC00799A4, 0xC006C330] },                  // the second is the synth build's
    { id: "switch-chosen", sites: [0xC0079A78, 0xC006C404] },
  ],
  "record-switch": [{ id: "engine-flag", sites: [0xC005D938, 0xC005443C] }],
  "motion-pass-end": [{ id: "set-playing", sites: [0xC0082BE8, 0xC00734EC] }],
  "record-step": [
    { id: "step-end", sites: [0xC005EC58, 0xC0055718] },
    { id: "note-written", sites: [0xC005C540, 0xC0053044] },
  ],
  "pattern-load-copy": [{ id: "copy-into-ram", sites: [0xC004AC44] }],
  "pattern-load-voices": [
    { id: "before-copy", sites: [0xC0079B90] },
    { id: "silence", sites: [0xC0079BE0] },
    { id: "reset", sites: [0xC0098C84] },
    { id: "after-copy", sites: [0xC0079C2C] },
  ],
  "note-cleanup": [{ id: "held-sources", sites: [0xC0045DAC] }],
  "note-flush": [{ id: "all-notes", sites: [0xC004A728, 0xC004A7A8, 0xC00492F4] }],
  "note-capacity": [{ id: "voice-mode", sites: [0xC005A884] }],
  "pad-input": [{ id: "busy-gate", sites: [0xC0044888] }],
  "command-end": [{ id: "busy-clear", sites: [0xC002D81C] }],
  // the loading bar's init and step in the load from the flash (tools/patch/load_bar.py:bar_init, bar_step)
  "load-bar": [{ id: "init", sites: [0xC004D8B4, 0xC004DCD0] }, { id: "step", sites: [0xC004D81C, 0xC004D928] }],
  "frame": [
    { id: "frame-call", sites: [0xC00836F0] },
    { id: "screen-tick", sites: [0xC00836F8] },
    { id: "screen-tick-entry", sites: [0xC006F178] },
    { id: "frame-hook", sites: [0xC00836FC] },
    { id: "picture", sites: [0xC0083708, 0xC0073D0C] },              // draws over the finished frame (tools/patch/sample_wave.py), the second is the synth build's
    { id: "display-flush", sites: [0xC008370C] },
  ],
  "type-set": [{ id: "setter", sites: [0xC0048A64] }],
  "filter-key": [{ id: "selection", sites: [0xC006FCE8] }],
  "filter-type-store": [{ id: "setter", sites: [0xC00495DC] }],
  "midi-in": [
    { id: "received-message", sites: [0xC002B28C, 0xC00283F8] },       // the MIDI task's step for a message from its queue (load-bar), the second is the synth build's
    { id: "channel-message", sites: [0xC002B2D8, 0xC002843C] },        // the second is the synth build's
  ],
  "ui-task-start": [                                                  // the synth's user interface task
    { id: "first-call", sites: [0xC00282E0] },                       // its first call (load-bar-synth: ui_gate)
    { id: "screens-built", sites: [0xC0028324] },                    // the call behind its screens (user-samples: ui_built)
  ],
  "pcm-loaded": [{ id: "end", sites: [0xC00473D0] }],                // the synth's PCM load returns its result (user-samples)
  "user-sample-errors": [{ id: "window", sites: [0xC00595F8, 0xC005964C] }],   // the synth's error window: a skipped sample's two lines (user-samples)
  // DATA UTILITY > IMPORT SAMPLE: the destination selector's range test (import-slots, tools/patch/import_slots.py)
  "import-destination": [{ id: "range", sites: [0xC006A23C] }],
  "osc-next-group": [{ id: "scan", sites: [0xC003B93C] }],          // the synth's oscillator list: next group, previous group, the knob's step
  "osc-group-start": [{ id: "first", sites: [0xC003B958] }],       // the first oscillator of the group the next-group step found
  "osc-prev-group": [{ id: "wrap", sites: [0xC003BA3C] }],
  "osc-step": [{ id: "wrap", sites: [0xC003BB3C] }],
  "osc-page-number": [{ id: "add", sites: [0xC006B8EC] }],          // the number the synth's OSC TYPE page shows
  "pattern-write": [
    { id: "write-command", sites: [0xC00383E0, 0xC00344BC] },   // the second is the synth build's
    { id: "entry", sites: [0xC004C28C, 0xC0046090] },   // the second is the synth build's
    { id: "staging-copy", sites: [0xC004C2BC] },
  ],
  "pattern-flash-write": [{ id: "tail", sites: [0xC002A0F4, 0xC00273F4] }],   // the second is the synth build's
  "save": [{ id: "entry", sites: [0xC004C1B4] }],
  "seq-step": [{ id: "step", sites: [0xC00589EC] }],
  "seq-beat": [{ id: "beat", sites: [0xC005BD7C] }],
  "seq-tick": [
    { id: "call", sites: [0xC005F354, 0xC005F518, 0xC0055E18, 0xC0055FDC] },   // touch-sync (tools/patch/touch_sync.py): the SeqTask's two calls of the tick, the last two are the synth build's
    { id: "tick", sites: [0xC005E918] },
  ],
  "mfx-source": [{ id: "to-effect", sites: [0xC0097F8C, 0xC0085584] }],   // touch-sync: the touch on its way to the master effect, the second is the synth build's
  "play": [{ id: "state-machine", sites: [0xC0083000] }],
  "stop": [{ id: "transport-stop", sites: [0xC0082D40] }],
  "rec": [{ id: "rec-ready", sites: [0xC0082944] }],
  "menu-ring": [
    { id: "factory", sites: [0xC006E664, 0xC006E68C, 0xC0061B68, 0xC0061B90] },
    { id: "neighbours", sites: [0xC0064D84, 0xC0061880, 0xC0064430, 0xC0067754, 0xC0067720, 0xC0065B8C, 0xC0065B20, 0xC006BCAC] },
  ],
  // CUT GROUPS (tools/patch/script_cut.s): the start of every note of a part, steps, pads, Gate Arp and MIDI in
  "note-on": [{ id: "part-note-on", sites: [0xC005AD44] }],
  "data-util-screen": [
    { id: "enter-list", sites: [0xC00624F4, 0xC0062518] },
    { id: "edit-slots", sites: [0xC00623C0, 0xC0062448] },
    { id: "list-exit", sites: [0xC0061F2C] },
  ],
  "sample-edit-screen": [{ id: "edit-slots", sites: [0xC0069BB8, 0xC0069C88] }],
  "menu-top-level": [{ id: "screen-switch", sites: [0xC006E8D8, 0xC0061DDC] }],
  "menu-write": [{ id: "write-key", sites: [0xC006F094] }],
  "screen-switch": [{ id: "switch-post", sites: [0xC0083D7C, 0xC0074350] }],   // the second is the synth build's
  "menu-counter": [{ id: "page-counter", sites: [0xC008A83C, 0xC008A8A8] }],
  "led-meter": [{ id: "meter-update", sites: [0xC0088284] }],
  "backlight": [
    { id: "power-save-switch", sites: [0xC0028AB4] },
    { id: "pin-setters", sites: [0xC0016C98, 0xC0016CE0, 0xC0016D28] },
    { id: "dim-irq", sites: [0xC00289F4] },
  ],
  "lcd-invert": [{ id: "page-write", sites: [0xC00161A4] }],
  "display-send": [{ id: "page-compare", sites: [0xC0016084] }],
  "power-off": [{ id: "hold-wait", sites: [0xC0038A74] }],
  // the power-off patch's emergency exit (tools/patch/power_off.py, emergency_source)
  "power-key": [{ id: "busy-reset", sites: [0xC0028D08] }],
  "card-wait": [
    { id: "data", sites: [0xC001C1E4, 0xC001C370] },
    { id: "datdne", sites: [0xC001C274, 0xC001C400] },
  ],
  "flash-write": [{ id: "entry", sites: [0xC0029AB8] }],
  "sysex-request": [
    { id: "classify", sites: [0xC0026A8C, 0xC002240C] },   // the second of each is the synth build's
    { id: "process", sites: [0xC0026418, 0xC0021D70] },
  ],
  "tap-led": [
    { id: "beat-flash", sites: [0xC00881E0] },
    { id: "led-tick", sites: [0xC0087740] },
  ],
  "pad-note": [
    { id: "keyboard-pad", sites: [0xC0044B3C] },
    { id: "pad-light", sites: [0xC008878C] },
  ],
  "led-tick-body": [{ id: "before-loop", sites: [0xC008774C] }],
  "led-tick-end": [{ id: "tick-end", sites: [0xC00877D4] }],
  "led-send": [
    { id: "compare", sites: [0xC0087608] },   // meter_dedupe_hook (script_menu.s): the meter LEDs send only a change
    { id: "sender", sites: [0xC00876A8] },
  ],
  "mode-key": [{ id: "mode-keys", sites: [0xC006FEDC] }],
  "led-timer": [{ id: "callback", sites: [0xC0089D90] }],
  // voice-refresh (tools/patch/voice_refresh.py): the entry of the DSP mailbox wrapper, and the VoiceTask's visit of a sounding part
  "dsp-mailbox": [{ id: "wrapper-entry", sites: [0xC0014CE8] }],
  "voice-service": [
    { id: "voice-end-poll", sites: [0xC0096F74] },
    { id: "refresh", sites: [0xC0096F7C, 0xC009701C] },
  ],
};

/** Patch id pairs that cannot be applied together, with the reason shown to the user. */
export const INCOMPATIBLE = [
  {
    patches: ["splash-editor", "script-runtime"],
    sharedSites: [0xC002ADAC, 0xC0064D3C],
    reason: "Start-Haken 0xC002ADAC oder Global-Literal 0xC0064D3C ist doppelt beansprucht. Die gemeinsame BLECHTRIBE-Laufzeit bringt den Startbild-Editor als eingebautes Modul mit.",
  },
];
