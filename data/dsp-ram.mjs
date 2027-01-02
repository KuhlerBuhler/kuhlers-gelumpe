/** DSP addresses, separate from the ARM RAM window. Intervals are half open. */
export const DSP_FREE_RUNS = [
  {
    start: 0x01C82000, end: 0x01D00000,
    what: "Common free SDRAM below the DSP heaps",
    evidence: "docs/messungen/2026-11-20-dsp-sdram-freiraum.md",
  },
  {
    start: 0x01F12000, end: 0x02000000,
    what: "Common free SDRAM above the original DSP program",
    evidence: "docs/messungen/2026-11-20-dsp-sdram-freiraum.md",
  },
];

export const DSP_PROTECTED = [
  { id: "original-program", start: 0x01F00000, end: 0x01F12000 },
  { id: "sdram-heap-0", start: 0x01D00000, end: 0x01E00000 },
  { id: "sdram-heap-3", start: 0x01E00000, end: 0x01F00000 },
  { id: "l1-data-a", start: 0xFF800000, end: 0xFF804000 },
  { id: "l1-data-b", start: 0xFF900000, end: 0xFF908000 },
  { id: "l1-program", start: 0xFFA00000, end: 0xFFA14000 },
];

const tube = { start: 0xFF803FD0, end: 0xFF804000, what: "Tube parameters and lowpass state", source: "tools/dsp/tube_model.py:BLOCK_SIZE" };
const stage2 = [];
for (let part = 0; part < 16; part++) {
  const state = 0xFF906320 + part * 0x118;
  const coefficients = 0xFF9074D4 + part * 0xB4;
  stage2.push(
    { start: state, end: state + 0x84, what: `Stage 2 state, part ${part + 1}`, source: "tools/patch/stage2_memory.py:STATE_USED" },
    { start: coefficients, end: coefficients + 0xA0, what: `Stage 2 coefficients, part ${part + 1}`, source: "tools/patch/stage2_memory.py:COEF_USED" },
    { start: coefficients - 0xC8, end: coefficients - 0xC8 + 4, what: `Stage 2 coefficient back-reference, part ${part + 1}`, source: "tools/patch/stage2_memory.py:COEF_BACK" },
  );
}

/** Fixed DSP state of existing patches, active only when that owner is selected. */
export const DSP_PATCH_RAM = {
  "tube-curve": [tube],
  "tube-curve-synth": [tube],
  "stage2-memory": stage2,
  // free on the synth only: the red's sample memory reaches to 0x01C65EC0
  "user-samples": [{ start: 0x01382000, end: 0x01D00000, what: "PCM of the [User] samples", source: "tools/patch/user_samples.py:USER_PCM" }],
};
