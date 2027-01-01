/** What the Sample Generator and the Stem Extractor made on this computer, as sounds a catalog can take. */
import { SAMPLE_MAX } from "../../src/sample-file.mjs";
import { aiError } from "./ai-client.mjs";
import { t } from "./i18n.mjs";
import { titleOf } from "./sample-sounds.mjs";
import { RATE, STEMS, stemTitle } from "./stems-page.mjs";

/**
 * `tooLong`: more audio than a sample file takes, so it has to be cut first.
 * @typedef {{ name: string, seconds: number, bpm?: number, tooLong: boolean, wav: () => Promise<Uint8Array> }} MadeSound
 * @typedef {{ id: string, name: string, sounds: MadeSound[] }} MadeSounds a page with its sounds
 */

/** @returns {() => Promise<MadeSounds[]>} the pages that have sounds, read anew with every call */
export function aiSounds(client) {
  const results = tool => client.read("ai_results", { tool }).catch(() => []);
  const wav = (tool, id, name) => async () => {
    try { return new Uint8Array(await client.read("ai_result_read", { tool, id, name })); } catch (code) { throw new Error(aiError(code)); }
  };
  /** Both tools write 16 bit stereo. */
  const tooLong = seconds => seconds * RATE * 4 > SAMPLE_MAX;
  return async () => {
    const [samples, songs] = await Promise.all([results("samples"), results("stems")]);
    return [
      { id: "sample-ai", name: t("nav.sampleAi"), sounds: samples.map(sound => ({ name: titleOf(sound), seconds: sound.seconds, tooLong: tooLong(sound.seconds), wav: wav("samples", sound.id, "sound") })) },
      { id: "stems", name: t("nav.stems"), sounds: songs.flatMap(song => song.stems.filter(stem => stem in STEMS).map(stem => ({ name: stemTitle(stem, song), seconds: song.seconds, bpm: song.bpm, tooLong: tooLong(song.seconds), wav: wav("stems", song.id, stem) }))) },
    ].filter(page => page.sounds.length);
  };
}
