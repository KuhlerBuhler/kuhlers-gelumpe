# Card and file format

[Deutsche Version](card.md) | English version | [All pages](../plugins.en.md)

Plugins are on the SD card in `KORG/blechtribe/Plugin/`. The app puts them there, over USB or straight onto a card in the computer. Whoever does it by hand
finds the folders and files here.

## Getting a plugin onto the device

- **With USB:** "To device" sends the plugin to the connected Electribe. It is then on the device under BLECH, PLUGINS.
- **With the card in the computer:** "To card" writes it into the folder and creates the folder when it is missing. The app finds the card by its `KORG`
  folder.
- **By hand:** "Download" gives you the file. Put it into `KORG/blechtribe/Plugin/`. The folder is called `Plugin`, without an s.

A plugin that is new on the card is off. Switch it on in the [BLECH menu](blech-menu.en.md#plugins) on the page ACTIVE, then it runs at once and at every
start.

## Folders

| Folder or file in `KORG/blechtribe/` | Content |
|---|---|
| `Plugin/<name>.blech` | One plugin with its description and source text |
| `Plugin/e2sPlugin.all` | All plugins that start at power-on |
| `Plugin/store.a.bin`, `store.b.bin` | The `korg.store` values of all plugins |
| `Plugin/Data/<name>/00.bin` to `15.bin` | The files a plugin writes with `korg.file.write` |
| `Gif/GIF00.E2G` to `GIF99.E2G` | Pictures for `korg.file.frame` |
| `Media/` | Start images (`.bmp`) and animations (`.blla`): `loading.blla` plays while loading, `poweroff.blla` when switching off |
| `settings.a.bin`, `settings.b.bin` | The settings of the BLECH menu, the device keeps them without a card too |

## The `.blech` file

The file holds the finished, translated plugin, followed by its description and its source text. That is why every `.blech` can be opened in the editor
again.

The description is the `//` lines at the very top of the code. An empty `//` line starts a new paragraph. The device shows it on the page DESCRIPTION:

```js
// Counts every press of TAP.
//
// The count stays after switching off.
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

## What happens at power-on

1. The Electribe reads `e2sPlugin.all`. When the file is damaged, it starts without plugins. When only one plugin in it is damaged, the others run.
2. The body of every plugin runs.
3. As soon as the main screen is there, `ready` comes.

Holding EXIT at power-on starts it without plugins. That helps when a plugin gets in the way.

**Foreign plugins:** the editor notes in the file that a plugin has been test run. Without that note the plugin waits on the device for you to agree with WRITE. The
note is a hint, not a protection: anyone can set it.

## Pictures

- **`.bmp`:** 128 by 64 pixels, 1 bit per pixel, uncompressed. The darker colour is drawn.
- **`.blla`:** a loading animation, see [loading animation](../hintergrund/ladeanimation.md) (German).
- **`.E2G`:** a series of pictures. `tools/gif/gif2e2g.py` makes it from a GIF or from several pictures.

In `Media/` at most 64 files of each kind count, no subfolders and no names that start with a dot.

## For the curious

The layout of every file, byte by byte, is in the
[technology of the plugins](../hintergrund/plugin-technik.md#dateien-auf-der-karte) (German).
