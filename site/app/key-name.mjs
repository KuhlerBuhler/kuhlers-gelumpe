import { t } from "./i18n.mjs";
import { noteLabel } from "../../src/map/convert.mjs";

/** "a-Moll · A3" in German, "A minor · A3" in English: the table says how the note of a minor key is written. */
export function keyName({ key, mode, note = null }) {
  const name = t(mode === "minor" ? "key.minor" : "key.major", { note: mode === "minor" && t("key.noteCase") === "lower" ? key.toLowerCase() : key });
  return note === null ? name : `${name}\u00a0·\u00a0${noteLabel(note)}`;
}
