# Test status

[Deutsche Version](status.md) | English version | [All pages](../plugins.en.md)

Plugins are checked on three levels. This page says what has run where.

| Level | What it shows |
|---|---|
| Simulator | The code does what it should. The preview in the editor checks this way too |
| Emulator | The real firmware runs the plugin, on Hacktribe, red and blue |
| Device | It runs on a real Electribe |

## Has run on the device

- The firmware with the plugin runtime, on the red Electribe.
- The BLECH menu with CUSTOMIZATION, FEATURES, SPLASH IMPORT and SPLASH DRAW.
- Switching plugins on and off, reading and writing `e2sPlugin.all`.
- Stored values with `korg.store`.
- LIVE RELOAD, RANDOM SLOT, Better Accent and Easy Slides, according to their authors.

## Has run only in the emulator or simulator

Everything else. Where a call links to a measurement, that says what is checked where.

## Open on the device

- **Computing time:** how much of the 5 ms per frame a plugin needs on the device.
- **Dropouts:** whether music runs cleanly next to a large plugin.
- **Card:** how long writing and reading pictures take on a real card.
- **Display colour and `korg.ledHold`** on battery with power save.
- **Touchpad:** whether `x` goes from 0 to 1023 over the whole surface.
- **MANAGE PLUGINS and EXPORT ALL PLUGINS** in DATA UTILITY.
- **Apps:** opening, closing and the keys of the open app.

A plugin that runs or does not run on your device helps. Write it in an
[issue](https://github.com/KuhlerBuhler/kuhlers-gelumpe/issues), best with the device and the version from BLECH, VERSION. The steps for a firmware test of your own
are under [firmware file](../geraetetests/blech-datei.md) (German).

## For the curious

All checks with their measurements and the open technical questions are in the
[technology of the plugins](../hintergrund/plugin-technik.md#im-emulator-geprüft) (German).
