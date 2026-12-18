/**
 * The RAM of the ESX-1's OS for the patches of its .BSS (`builds: ["esx"]`, docs/esx-patcher.md): the counterpart of
 * data/patch-ram.mjs and, for the placement check (`checkRamPlacement` in src/ramspans.mjs), of the window and the regions
 * of data/protected.mjs. src/hooks.mjs takes the OS's code from here, src/patch.mjs the image, the OS's RAM in it and the
 * compensation word.
 *
 * The bootloader loads the .BSS to 0x0C080000: its content first, its 32-byte head last, so file offset f lies at RAM
 * f - 0x20 + 0x0C080000 and the head at 0x0C27FFE0. Behind the OS's code and data the OS keeps RAM of its own in the image
 * (OS_RAM): its first call clears the one part, its kernel hands out the other at run time, so a patch can rely on no
 * byte there. Free runs are measured, not taken from the bytes (behind the pool the .BSS has no erased runs like the
 * Electribe 2's image): tools/esx/emu/ramwatch.py over every start way and the phases of a run. Intervals are half open,
 * RAM addresses.
 */
const WORD = "docs/messungen/2026-12-06-esx-ausgleichswort.md";
const START = "docs/messungen/2026-11-29-esx-start.md";
const FREE = "docs/messungen/2026-12-06-esx-ram-frei.md";

/** Where the bootloader loads the OS: the 0x200000 bytes of the .BSS, as the start phase is watched. */
export const IMAGE = {
  id: "os-image", space: "ram", start: 0x0c080000, end: 0x0c280000, deny: "write",
  what: "Abbild des OS (.BSS): Inhalt ab 0x0C080000, der 32-Byte-Kopf dahinter",
  evidence: "docs/messungen/2026-12-02-esx-startphase.md, Startphase als Adressbereiche",
};

/** The 32-byte head of the .BSS: first in the file, behind the content in RAM. */
export const HEAD = {
  start: 0x0c27ffe0, end: 0x0c280000,
  what: "Kopf der .BSS hinter dem Inhalt, in dem der Bootloader \"BSS\" sucht",
  evidence: `${START}, Das interne NAND und die Karte`,
};

/** The OS's code and data: file 0x20 to 0x6DA10, up to the RAM its first call clears. */
export const CONTENT = {
  start: 0x0c080000, end: 0x0c0ed9f0,
  what: "Code und Daten des OS bis zum RAM, das sein erster Aufruf löscht",
  evidence: `${WORD}, Das Abbild im RAM`,
};

/**
 * RAM the OS keeps inside the image: cleared by its first call, or its kernel's pool, handed out at run time. A patch
 * can rely on no byte of it.
 */
export const OS_RAM = [
  {
    id: "os-bss", start: 0x0c0ed9f0, end: 0x0c17a3af,
    what: "RAM des OS, das sein erster Aufruf (0x0C0CC4EC) mit Nullen löscht, zwei Bereiche",
    evidence: `${WORD}, Das Abbild im RAM`,
  },
  {
    id: "kernel-pool", start: 0x0c17a3b0, end: 0x0c1aa3b0,
    what: "Speicherpool des Kernels, den das OS im Betrieb vergibt, Anfang im Wort 0x0C0E0760, Größe 0x30000",
    evidence: `${WORD}, Das Abbild im RAM`,
  },
];

/**
 * The word that keeps the 32-bit words of a patched .BSS at 0: the last of the file, which no measured start way and
 * no measured run reads.
 */
export const SUM_WORD = {
  id: "sum-word", start: 0x0c27ffdc, end: 0x0c27ffe0,
  what: "Ausgleichswort der Wortsumme, Datei 0x1FFFFC, das letzte Wort vor dem Kopf",
  evidence: WORD,
};

/** RAM no patch may use: the compensation word, which only applyPatches writes (src/patch.mjs refuses a change there). */
export const RESERVED = [SUM_WORD];

/**
 * Runs of the image where a patch may keep code and RAM of its own: Korg's bytes behind the kernel's pool up to the
 * compensation word, which the bootloader loads as the file holds them and which no start way and no measured phase of
 * a run reads, runs or writes, with the same behaviour when they are poisoned.
 */
export const FREE_RUNS = [{
  start: 0x0c1aa3b0, end: 0x0c27ffdc,
  what: "das Abbild hinter dem Speicherpool des Kernels bis zum Ausgleichswort",
  evidence: `${FREE}, Das Abbild hinter dem Pool`,
}];

/**
 * RAM behind the image where a patch may keep buffers of its own: from the image's end up to the head of the file the
 * bootloader's update loads from the card; no start way and no measured phase of a run touches it.
 */
export const HIGH_RUNS = [{
  start: 0x0c280000, end: 0x0c2cffe0,
  what: "SDRAM hinter dem Abbild bis zum Puffer des Updates im Bootloader",
  evidence: `${FREE}, Hinter dem Abbild`,
}];

/** The SDRAM of the ESX-1: nothing outside it is RAM. */
export const WINDOW = {
  start: 0x0c000000, end: 0x0e000000,
  what: "SDRAM der ESX-1, 32 MiB",
  evidence: "docs/messungen/2026-11-29-esx-sh3-kern.md, PC-relativer Ladebefehl im Verzögerungsslot",
};

/**
 * What the placement check names when an area misses every free run, in the shape of data/protected.mjs's regions.
 * Behind the image: the bootloader's update buffer, the global block and the rest of the SDRAM, which the OS uses.
 */
export const REGIONS = [
  IMAGE,
  {
    id: "bootloader-ram", space: "ram", start: 0x0c000000, end: 0x0c02eeb4, deny: "write",
    what: "Kopien des Bootloaders im RAM, Code und Daten, die auch das OS aufruft und liest",
    evidence: `${START}, Der Bootloader`,
  },
  { id: "os-content", space: "ram", start: CONTENT.start, end: CONTENT.end, deny: "write", what: CONTENT.what, evidence: CONTENT.evidence },
  ...OS_RAM.map(r => ({ ...r, space: "ram", deny: "write" })),
  { ...SUM_WORD, space: "ram", deny: "write" },
  { id: "os-head", space: "ram", start: HEAD.start, end: HEAD.end, deny: "write", what: HEAD.what, evidence: HEAD.evidence },
  {
    id: "update-buffer", space: "ram", start: 0x0c2cffe0, end: 0x0c2d0000, deny: "write",
    what: "Kopf der Datei, die ein Update des Bootloaders von der Karte hierher lädt; ihr Inhalt folgt ab 0x0C2D0000",
    evidence: `${FREE}, Hinter dem Abbild`,
  },
  {
    id: "global-block", space: "ram", start: 0x0c2d0000, end: 0x0c2d0200, deny: "write",
    what: "Globalblock: der Sektor ab NAND-Sektor 0x17E0, den die Init-Folge bei jedem Start lädt",
    evidence: `${START}, Globalblock und MIDI-Empfang`,
  },
  {
    id: "os-sdram", space: "ram", start: 0x0c2d0200, end: 0x0e000000, deny: "write",
    what: "SDRAM des OS hinter dem Globalblock: seine Puffer; der Start von einem neuen NAND und All Init lesen es bis zum Ende",
    evidence: `${FREE}, Hinter dem Abbild`,
  },
];
