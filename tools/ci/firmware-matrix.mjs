import { fileURLToPath } from "node:url";
import { HACKTRIBE_SHA256, STOCK_SHA256, SYNTH_SHA256, HACKTRIBE_BLUE_SHA256, ESX_SHA256 } from "../../src/patcher.mjs";

const FIRMWARES = [
  { name: "hacktribe", secret: "E2_VSB_URL", sha256: HACKTRIBE_SHA256 },
  { name: "red", secret: "E2_VSB_STOCK_URL", sha256: STOCK_SHA256 },
  { name: "blue", secret: "E2_VSB_SYNTH_URL", sha256: SYNTH_SHA256 },
];
// Hacktribe for the blue gives the same patched copy as Hacktribe. Only its boot differs: the blue's user-data mark picks
// other card folders and its flash has no red sample bank. One job runs the start scenarios (tools/verify-patches.mjs).
const HACKTRIBE_BLUE = { name: "hacktribe-blue", secret: "E2_VSB_URL", sha256: HACKTRIBE_SHA256, blue_head: HACKTRIBE_BLUE_SHA256, kind: "quick" };

/**
 * The ESX-1's three files, the one set its emulator is checked on (docs/esx-emulator.md): bootloader 1.01
 * (ESX0101F.BFS), OS 1.02 (ESX0102N.BSS) and DSP program 1.02 (ESX0102D.BDS), each with the secret of its download and
 * the SHA-256 of Korg's file (.github/workflows/esx-firmware-check.yml, `firmware-matrix.mjs esx`); the OS's is the one the
 * Patcher takes as Korg's (src/patcher.mjs, ESX_SHA256).
 */
export const ESX_FIRMWARE = {
  bfs: { secret: "ESX_BFS_URL", sha256: "cf6ac4f31f6720f1cb3b87eed9465bd491c0e6dd7cdbb052c8767c44e0f81e91" },
  bss: { secret: "ESX_BSS_URL", sha256: ESX_SHA256 },
  bds: { secret: "ESX_BDS_URL", sha256: "16976c73a8e0fe3b9f5bbf9591297355184751d7928d09c0c7487f6e92f6ab86" },
};

export function firmwareMatrix(count, { full = true, cases = "all" } = {}) {
  if (!Number.isSafeInteger(count) || count < 1 || count > 64) throw new Error("firmware shards must be an integer from 1 to 64");
  if (typeof full !== "boolean" || typeof cases !== "string") throw new Error("full must be boolean and cases must be a string");
  const firmwares = FIRMWARES.map(f => ({ ...f, artifact: `firmware-shard-${f.name}--${count}` }));
  const editor = full || cases === "all" || cases.split(",").some(c => c.trim() === "fx_card_cases");
  const smokes = firmwares.map(f => ({ ...f, kind: "start" }));
  smokes.push(HACKTRIBE_BLUE);
  if (editor) smokes.push(...firmwares.map(f => ({ ...f, kind: "editor" })));
  // The boot menu's whole way between a red and a blue copy needs both originals in one job (test/emulator-boot-chain.test.mjs).
  if (full || cases === "all" || cases.split(",").some(c => c.trim() === "boot_menu_cases")) {
    const blue = firmwares.find(f => f.name === "blue");
    smokes.push(...firmwares.filter(f => f !== blue).map(f => ({ ...f, kind: "boot-chain", blue_secret: blue.secret, blue_sha256: blue.sha256 })));
  }
  return { firmwares, parts: Array.from({ length: count }, (_, i) => i + 1), smokes };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (process.argv[2] === "esx") {
    console.log(`firmware=${JSON.stringify(ESX_FIRMWARE)}`);
  } else {
    if (process.argv[3] !== undefined && !["true", "false"].includes(process.argv[3])) throw new Error("full must be true or false");
    const matrix = firmwareMatrix(Number(process.argv[2]), { full: process.argv[3] !== "false", cases: process.argv[4] ?? "all" });
    for (const [key, value] of Object.entries(matrix)) console.log(`${key}=${JSON.stringify(value)}`);
  }
}
