# The editor

[Deutsche Version](editor.md) | English version | [All pages](../plugins.en.md)

The editor is in the app under Plugins. You write plain text, the preview shows the result on a drawn Electribe.

## The pages under Plugins

- **Catalog:** finished plugins. A click on a card shows description, preview and code. "Open as own plugin" makes a copy you can change.
- **My plugins:** your own. "Save all" writes them all into one `e2sPlugin.all`.
- **Editor:** this is where you write.
- **Documentation:** these pages, with search and also without the internet.

Your own plugins are kept in the storage of the app or the browser and do not leave it. Back them up with "Download".

## Creating a plugin

"New plugin" asks for the name and the kind: app in GAMES, app in TOOLS or background. You get a short plugin that already runs. The name starts with a letter and
has at most 15 plain ASCII characters.

## While writing

- **Suggestions:** type `korg.` and choose from the list. Enter puts in the call with its values, Tab jumps to the next value. Ctrl+Space opens the list by hand,
  Escape closes it.
- **Explanation:** move the mouse over a name or put the cursor into a call. You see what it does and which values work.
- **Errors** are underlined in the text and listed below the editor. A click on one puts the cursor there.
- **Keys:** Ctrl+] and Ctrl+[ indent and outdent, Ctrl+Z undoes. On the Mac use Cmd. Tab leaves the text field when no suggestions are open.

## Preview

The preview runs the plugin on a simulated Electribe. Keys, pads, knobs and touchpad can be clicked. If the plugin has an app, it is already open, EXIT closes
it.

Two things differ from the device: the font on the display, and plugins that are too slow go unnoticed. The firmware itself runs in the
[emulator](../glossary.en.md#emulator).

## Test run

Before a plugin goes to the device it has to pass a test run. "Test run" starts it fresh, plays it through and checks which lines ran.

- **Green** has run, **yellow** never has, **red** made an error.
- **Record inputs** remembers what you press in the preview. The next test run plays it back, so the lines for keys and pads run too.
- **When yellow lines remain,** the app asks once before saving.
- **An error** blocks saving. Every change to the text needs a new test run.

## The console

The console is under Emulator on the left. `run("name")` starts one of your plugins or one from the catalog. A line with `korg.` runs once right away, for example
`korg.display.text("Hi", 0, 0)`.

Everything else is JavaScript for the emulator, for example `start`. With "Forward to real device" a script goes to the connected Electribe after passing its test run.
When the emulator is off and an Electribe is connected, keys, knobs and pads act on the device directly. Commands that write to the device are refused by the
console then.

## Getting a plugin into the catalog

A new plugin gets into the catalog with a pull request on GitHub, as an entry in `data/script/presets.mjs`. How the editor is built is in the
[technology of the plugins](../hintergrund/plugin-technik.md#der-editor) (German).
