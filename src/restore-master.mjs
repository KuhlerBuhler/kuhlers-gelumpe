/** Copy a factory master effect from the user's red firmware and preserve the displaced effect. */
import { addPreset, locatePresets, presetSpans, recordOf, RECORD } from "./presets.mjs";
import { FxRecord } from "./record.mjs";

export const RED_MASTER_EFFECTS = [{ slot: 10, factory: "Slicer", displaced: "Big Hall" }];

const nameAt = (bytes, slot) => {
  const at = recordOf(bytes, "mfx", slot);
  return at && new FxRecord(bytes.slice(at.file, at.file + RECORD), "mfx").name.trim();
};

/** Both images are validated by the caller. Never changes the inputs, including on failure. */
export function restoreMasterEffects(target, stock, effects) {
  const fail = reason => ({ ok: false, reason });
  if (!locatePresets(target) || !locatePresets(stock)) return fail("Preset tables not found");
  let out = Uint8Array.from(target);
  for (const { slot, factory, displaced } of effects) {
    if (nameAt(stock, slot) !== factory) return fail(`Missing factory effect ${factory} at ${slot}`);
    const current = nameAt(out, slot);
    if (current === factory) continue;
    if (current !== displaced) return fail(`Master slot ${slot} does not contain ${displaced}`);
    const old = recordOf(out, "mfx", slot);
    const original = recordOf(stock, "mfx", slot);
    const saved = out.slice(old.file, old.file + RECORD);
    const appended = addPreset(out, "mfx", slot);
    if (!appended.ok) return fail(appended.reasons.join(" "));
    out = appended.bytes;
    out.set(saved, appended.file);
    out.set(stock.subarray(original.file, original.file + RECORD), recordOf(out, "mfx", slot).file);
  }
  const spans = presetSpans(out);
  return { ok: true, bytes: out, allow: spans.data, allowCode: spans.code };
}
