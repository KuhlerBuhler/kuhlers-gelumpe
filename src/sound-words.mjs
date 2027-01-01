/**
 * What the Sample Generator offers to pick, and the English description it makes of it. The tags and the order follow Stability's guide
 * (docs/guides/prompting.md in Stability-AI/stable-audio-3): one-shots come from `TrackType: SFX` with the source, how it
 * sounds and how it ends; loops from `TrackType: Instrument` with genre, instrument, mood and tempo.
 *
 * `name` is the same in every language, `label` a key of the page's texts, `say` what the model reads.
 */
const BEATS = 16;

/** `words`: the sounds that fit it, by their id in WORDS; `seconds`: how long it usually is. */
export const SHOTS = [
  { id: "kick", name: "Kick", say: "kick drum one-shot", seconds: 1, words: ["hard", "soft", "distorted", "click", "sub", "short", "long", "dry", "dark", "warm"] },
  { id: "snare", name: "Snare", say: "snare drum one-shot", seconds: 1, words: ["hard", "soft", "distorted", "click", "noisy", "short", "long", "dry", "hall", "metallic"] },
  { id: "clap", name: "Clap", say: "hand clap one-shot", seconds: 1, words: ["hard", "soft", "distorted", "click", "noisy", "short", "dry", "hall", "wide", "crushed"] },
  { id: "hat", name: "Hi-Hat", say: "hi-hat one-shot", seconds: 1, words: ["hard", "soft", "short", "long", "metallic", "noisy", "bright", "dry", "hall", "crushed"] },
  { id: "percussion", label: "soundai.kind.percussion", say: "percussion hit one-shot", seconds: 1, words: ["hard", "soft", "distorted", "metallic", "short", "long", "dry", "hall", "dark", "bright"] },
  { id: "bass", name: "Bass", say: "synth bass note", seconds: 2, words: ["hard", "distorted", "sub", "squelchy", "dark", "warm", "short", "long", "wide", "crushed"] },
  { id: "lead", name: "Lead", say: "synth lead note", seconds: 2, words: ["hard", "soft", "distorted", "squelchy", "bright", "dark", "wide", "short", "long", "hall"] },
  { id: "stab", name: "Stab", say: "synth chord stab", seconds: 1, words: ["hard", "distorted", "short", "dark", "bright", "wide", "warm", "hall", "metallic", "crushed"] },
  { id: "pad", label: "soundai.kind.pad", say: "sustained synth pad chord", seconds: 6, words: ["soft", "dark", "bright", "warm", "wide", "noisy", "hall", "dreamy", "sad", "euphoric"] },
  { id: "effect", label: "soundai.kind.effect", say: "transition sound effect", seconds: 4, words: ["rising", "falling", "distorted", "noisy", "metallic", "dark", "bright", "wide", "hall", "crushed"] },
];
export const LOOPS = [
  { id: "drums", name: "Drums", say: "drum machine beat", words: ["hard", "distorted", "rolling", "hypnotic", "aggressive", "dry", "hall", "dark", "metallic", "crushed"] },
  { id: "percussion", label: "soundai.kind.percussion", say: "percussion groove without kick drum", words: ["hard", "soft", "rolling", "hypnotic", "metallic", "dry", "hall", "dark", "bright", "crushed"] },
  { id: "bassline", name: "Bassline", say: "synth bassline", words: ["hard", "distorted", "sub", "squelchy", "rolling", "hypnotic", "aggressive", "dark", "warm", "crushed"] },
  { id: "melody", label: "soundai.kind.melody", say: "synth melody", words: ["hard", "soft", "squelchy", "hypnotic", "dark", "bright", "dreamy", "sad", "euphoric", "hall"] },
  { id: "chords", label: "soundai.kind.chords", say: "synth chord progression", words: ["soft", "warm", "wide", "dark", "bright", "dreamy", "sad", "euphoric", "hall", "crushed"] },
  { id: "track", label: "soundai.kind.track", say: "instrumental groove with drums, bass and synths", type: "Music, VocalType: Instrumental", words: ["hard", "distorted", "rolling", "hypnotic", "aggressive", "dark", "dreamy", "sad", "euphoric", "crushed"] },
];
export const STYLES = [
  { id: "hardtek", name: "Hardtek", say: "hardtek free tekno", bpm: 175 },
  { id: "tribe", name: "Tribe", say: "tribe free tekno", bpm: 180 },
  { id: "techno", name: "Techno", say: "techno", bpm: 135 },
  { id: "acid", name: "Acid", say: "acid techno", bpm: 140 },
  { id: "hardcore", name: "Hardcore", say: "hardcore gabber", bpm: 180 },
  { id: "psytrance", name: "Psytrance", say: "psytrance", bpm: 145 },
  { id: "house", name: "House", say: "house", bpm: 125 },
  { id: "dnb", name: "Drum & Bass", say: "drum and bass", bpm: 174 },
  { id: "dubstep", name: "Dubstep", say: "dubstep", bpm: 140 },
  { id: "hiphop", name: "Hip-Hop", say: "hip hop", bpm: 90 },
  { id: "industrial", name: "Industrial", say: "industrial", bpm: 130 },
  { id: "ambient", name: "Ambient", say: "ambient", bpm: 90 },
];
/** `not`: the word it cannot stand beside. */
export const WORDS = [
  { id: "hard", label: "soundai.word.hard", say: "hard hitting", not: "soft" },
  { id: "soft", label: "soundai.word.soft", say: "soft and gentle", not: "hard" },
  { id: "distorted", label: "soundai.word.distorted", say: "heavily distorted" },
  { id: "click", label: "soundai.word.click", say: "sharp punchy attack" },
  { id: "sub", label: "soundai.word.sub", say: "deep sub-bass" },
  { id: "short", label: "soundai.word.short", say: "very short with a fast decay", not: "long" },
  { id: "long", label: "soundai.word.long", say: "long slow decay", not: "short" },
  { id: "dry", label: "soundai.word.dry", say: "dry, recorded in a dead room", not: "hall" },
  { id: "hall", label: "soundai.word.hall", say: "cavernous hall reverb", not: "dry" },
  { id: "dark", label: "soundai.word.dark", say: "dark", not: "bright" },
  { id: "bright", label: "soundai.word.bright", say: "bright", not: "dark" },
  { id: "warm", label: "soundai.word.warm", say: "warm analog gear" },
  { id: "wide", label: "soundai.word.wide", say: "wide detuned stereo" },
  { id: "metallic", label: "soundai.word.metallic", say: "metallic" },
  { id: "noisy", label: "soundai.word.noisy", say: "noisy" },
  { id: "squelchy", label: "soundai.word.squelchy", say: "squelchy resonant filter" },
  { id: "crushed", label: "soundai.word.crushed", say: "gritty lo-fi bitcrushed" },
  { id: "rising", label: "soundai.word.rising", say: "pitch rising to a climax", not: "falling" },
  { id: "falling", label: "soundai.word.falling", say: "pitch falling", not: "rising" },
  { id: "rolling", label: "soundai.word.rolling", say: "rolling" },
  { id: "hypnotic", label: "soundai.word.hypnotic", say: "hypnotic" },
  { id: "aggressive", label: "soundai.word.aggressive", say: "aggressive" },
  { id: "dreamy", label: "soundai.word.dreamy", say: "dreamy" },
  { id: "sad", label: "soundai.word.sad", say: "melancholic" },
  { id: "euphoric", label: "soundai.word.euphoric", say: "euphoric" },
];
export const MODES = ["shot", "loop", "text"];
/** The models that make a one-shot and a loop: the small one for sounds knows no music, the small one for music no sounds. */
export const MODELS_FOR = {
  shot: ["sound-sfx", "sound-medium"],
  loop: ["sound-music", "sound-medium"],
  text: ["sound-sfx", "sound-music", "sound-medium"],
};
export const BPM = { min: 60, max: 220, usual: 140 };

const kindsOf = mode => (mode === "loop" ? LOOPS : SHOTS);
export const kindOf = ({ mode, kind }) => kindsOf(mode).find(({ id }) => id === kind.ids[0]) ?? null;
/** An own kind can use every word. */
export const wordsFor = kind => (kind ? kind.words.map(id => WORDS.find(w => w.id === id)) : WORDS);

/** The length to start with: a one-shot's own, four bars of a loop. */
export function usualSeconds(choice, longest) {
  const seconds = choice.mode === "loop" ? (BEATS * 60) / choice.bpm : kindOf(choice)?.seconds ?? 2;
  return Math.min(longest, Math.ceil(seconds));
}

/** What was picked from `table` and typed, as `read` gives each picked one. */
const said = (picked, table, read) => [...picked.ids.map(id => table.find(entry => entry.id === id)).filter(Boolean).map(read), ...picked.own];

/**
 * The description for the model. A picked group is `{ ids, own }`: ids of its table and words the user typed.
 * @param {{ mode: "shot" | "loop", kind: object, styles: object, words: object, bpm: number }} choice
 */
export function describeSound(choice) {
  const { mode, bpm } = choice;
  const say = entry => entry.say;
  const [what] = said(choice.kind, kindsOf(mode), say);
  const styles = said(choice.styles, STYLES, say);
  const words = said(choice.words, WORDS, say);
  if (mode === "shot") return ["TrackType: SFX", ["a single", ...styles, what].join(" "), ...words].join(", ");
  const type = kindOf(choice)?.type;
  return [`TrackType: ${type ?? "Instrument"}`, ...styles.map(s => `Genre: ${s.replace(/\b[a-z]/g, c => c.toUpperCase())}`), type ? `a loopable ${what}` : `a solo ${what} loop`, ...words, `${bpm} BPM`].join(", ");
}

/** The same in the words of the page; `t` gives the text of a key. */
export function nameSound(choice, t) {
  const read = entry => entry.name ?? t(entry.label);
  return [said(choice.kind, kindsOf(choice.mode), read)[0], said(choice.styles, STYLES, read).join(" "), said(choice.words, WORDS, read).join(", "), choice.mode === "loop" ? `${choice.bpm} BPM` : ""].filter(Boolean).join(" · ");
}
