/** Text in the runtime's 5 x 7 font as pixels, for the drawing board of the app. */
import { FONT, FONT_FIRST, FONT_LAST, GLYPH_WIDTH, GLYPH_HEIGHT, ADVANCE, UMLAUTS } from "../data/script/font.mjs";

/** Letters the runtime's font has no byte for, as column bytes like its own. */
const MORE = {
  "Ä": [0x79, 0x14, 0x12, 0x14, 0x79], "Ö": [0x3d, 0x42, 0x42, 0x42, 0x3d], "Ü": [0x3d, 0x40, 0x40, 0x40, 0x3d],
  "ß": [0x7e, 0x01, 0x49, 0x49, 0x36],
};
const PLAIN = { "„": '"', "“": '"', "”": '"', "‚": "'", "‘": "'", "’": "'", "\u2013": "-", "\u2014": "-" };

function columnsOf(char) {
  if (MORE[char]) return MORE[char];
  // An accent the font lacks is left out: é is drawn as e.
  const code = UMLAUTS[char] ?? (PLAIN[char] ?? char.normalize("NFD")[0]).charCodeAt(0);
  return code >= FONT_FIRST && code <= FONT_LAST && (code < 0x7f || UMLAUTS[char]) ? FONT[code - FONT_FIRST] : null;
}

/** One line of text as `{ bits, width, height }`, 1 is drawn; null when a character (Cyrillic, an emoji) is not in the font. */
export function pixelText(text) {
  const glyphs = [...text.normalize("NFC")].map(columnsOf);
  if (!glyphs.length || glyphs.includes(null)) return null;
  const width = glyphs.length * ADVANCE - (ADVANCE - GLYPH_WIDTH);
  const bits = new Uint8Array(width * GLYPH_HEIGHT);
  glyphs.forEach((columns, i) => {
    for (let x = 0; x < GLYPH_WIDTH; x++) {
      for (let y = 0; y < GLYPH_HEIGHT; y++) if (columns[x] >> y & 1) bits[y * width + i * ADVANCE + x] = 1;
    }
  });
  return { bits, width, height: GLYPH_HEIGHT };
}
