/**
 * Call chains of the ESX-1's OS 1.02 that patches of its .BSS (`builds: ["esx"]`) hook into: the counterpart of
 * data/hooks.mjs (docs/esx-patcher.md, "Haken-Register"; src/hooks.mjs reads this for a patch of the ESX-1).
 *
 * A chain lists the stages an event passes, upstream first; a stage groups sites at the same point of the way. A hook on
 * a site missing here is refused. Sites are RAM addresses of the OS's code (file offset = site - 0x0C080000 + 0x20). The
 * table starts with the one stage the system needs; a patch that needs another chain brings it.
 */
export const CHAINS = {
  start: [
    // The OS's init calls its key init 0x0C0CA89A through this pool word: loaded only at 0x0C0CB60E, the next
    // instruction is the jsr, and no word of the OS names the pool word. The load runs once per start, just before the
    // main loop, inside the start phase.
    {
      id: "key-init", sites: [0x0C0CB69C],
      evidence: "docs/messungen/2026-12-06-esx-ausgleichswort.md, Die Stelle des Start-Hakens",
    },
  ],
};

/** Patch id pairs that cannot be applied together, with the reason shown to the user. None for the ESX-1 yet. */
export const INCOMPATIBLE = [];
