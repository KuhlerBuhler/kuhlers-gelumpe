/**
 * The pages of the plugin documentation, in reading order: docs/plugins.md is the start, the others are
 * docs/plugins/<id>.md, each with its English twin `.en.md`. The page Dokumentation of the app shows them in this order,
 * tools/plugin-reference.mjs writes the list on the start page from it.
 */
const page = (id, group, de, en, textDe, textEn) => Object.freeze({ id, group, title: Object.freeze({ de, en }), text: Object.freeze({ de: textDe, en: textEn }) });

export const DOC_GROUPS = Object.freeze(["start", "reference", "device", "more"]);

export const DOC_PAGES = Object.freeze([
  page("start", "start", "Plugins für die Electribe", "Plugins for the Electribe", "Das erste eigene Plugin und kurze Rezepte.", "Your first own plugin and short recipes."),
  page("language", "start", "Sprache und Aufbau", "Language and structure", "Was ein Plugin schreiben darf, seine Grenzen und was bei einem Fehler passiert.", "What a plugin may contain, its limits and what happens on an error."),
  page("events", "reference", "Ereignisse", "Events", "Wann ein Plugin etwas tut: Tasten, Regler, Pads, Takt, Pattern, MIDI.", "When a plugin acts: keys, knobs, pads, beat, pattern, MIDI."),
  page("timers", "reference", "Zeit und Timer", "Time and timers", "Etwas später oder regelmäßig tun.", "Do something later or again and again."),
  page("display", "reference", "Apps und das Display", "Apps and the display", "Eine App anmelden, Text und Bilder zeichnen, Popups, Display-Licht.", "Register an app, draw text and pictures, popups, display light."),
  page("leds", "reference", "LEDs", "LEDs", "LEDs setzen, lesen und für das Plugin behalten.", "Set LEDs, read them and keep them for the plugin."),
  page("controls", "reference", "Tasten, Regler und Pads", "Keys, knobs and pads", "Eingaben lesen, von der Firmware fernhalten und selbst auslösen.", "Read inputs, keep them from the firmware and trigger them yourself."),
  page("names", "reference", "Alle Namen", "All names", "Tasten, LEDs und Regler mit Name und Nummer.", "Keys, LEDs and knobs with name and number."),
  page("patterns", "reference", "Pattern, Parts und Transport", "Patterns, parts and transport", "Tempo, Play und Stop, Pattern und Part wählen, Klangwerte lesen und setzen.", "Tempo, play and stop, choose pattern and part, read and set sound values."),
  page("steps", "reference", "Steps und Motion", "Steps and motion", "Noten im Pattern lesen und schreiben, Motion-Spuren bearbeiten.", "Read and write notes in the pattern, edit motion lanes."),
  page("midi", "reference", "MIDI", "MIDI", "Noten, CC und Program Change senden und empfangen.", "Send and receive notes, CC and program change."),
  page("audio", "reference", "Pegel, Spektrum und Samples", "Level, spectrum and samples", "Den Ton messen und Daten der Samples lesen.", "Measure the sound and read sample data."),
  page("storage", "reference", "Werte und Dateien speichern", "Store values and files", "Werte behalten, Datendateien und Bilder auf der Karte.", "Keep values, data files and pictures on the card."),
  page("settings", "reference", "Einstellungen und Menüseiten", "Settings and menu pages", "Global-Menü, BLECH-Einstellungen und eigene Menüseiten.", "Global menu, BLECH settings and your own menu pages."),
  page("coverage", "reference", "Was ein Plugin erreicht", "What a plugin reaches", "Jeder Teil der Electribe mit dem Aufruf, der ihn liest oder setzt.", "Every part of the Electribe with the call that reads or sets it."),
  page("old-calls", "reference", "Alte Plugins", "Old plugins", "Ältere Schreibweisen und was heute dafür steht.", "Older ways of writing and what stands for them today."),
  page("blech-menu", "device", "Das Menü BLECH", "The BLECH menu", "Plugins am Gerät einschalten und alle Seiten des Menüs.", "Switch plugins on at the device and all pages of the menu."),
  page("card", "device", "Karte und Dateiformat", "Card and file format", "Ordner und Dateien auf der SD-Karte.", "Folders and files on the SD card."),
  page("editor", "more", "Der Editor", "The editor", "Schreiben, Vorschau, Probe und Export.", "Write, preview, probe and export."),
  page("examples", "more", "Die Plugins im Katalog", "The plugins in the catalog", "Bedienung und Technik der fertigen Plugins.", "Use and technique of the finished plugins."),
  page("status", "more", "Teststand", "Test status", "Was im Emulator und was am Gerät geprüft ist.", "What is checked in the emulator and what on the device."),
]);

/** The path of a page below docs/, in German or English. */
export const docPath = (id, lang) => `${id === "start" ? "plugins" : `plugins/${id}`}${lang === "de" ? "" : `.${lang}`}.md`;
