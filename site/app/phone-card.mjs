/**
 * The SD card in the phone, for the Android app (src-tauri/src/card_android.rs). Android shows an app no card until the
 * person has opened its folder once; from then on the app finds that card by itself whenever it is in.
 */
import { t } from "./i18n.mjs";

export const onPhone = (scope = globalThis) => !!scope.__GELUMPE_MOBILE;

/** Says which folder to open and opens Android's window for it. The card `{ root, volume }`, or null when the person calls it off. */
export async function addPhoneCard(scope = globalThis) {
  if (!await scope.ui.confirm({ title: t("card.phone.title"), text: t("card.phone.text"), confirmLabel: t("card.phone.pick"), cancelLabel: t("common.cancel") })) return null;
  const added = await scope.__TAURI__.core.invoke("card_add");
  if (!added) return null;
  if (!added.korg) throw new Error(t("card.phone.noKorg"));
  return added.card;
}

/** The one card that is in the phone; with none or several the person opens the folder of theirs. */
export async function phoneCard(scope = globalThis) {
  const found = await scope.__TAURI__.core.invoke("blech_cards");
  return found.length === 1 ? found[0] : addPhoneCard(scope);
}
