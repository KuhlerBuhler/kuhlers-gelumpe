# Karte und Dateiformat

Deutsche Version | [English version](card.en.md) | [Alle Seiten](../plugins.md)

Plugins liegen auf der SD-Karte in `KORG/blechtribe/Plugin/`. Die App legt sie dorthin, über USB oder direkt auf eine Karte im Rechner. Wer es von
Hand macht, findet hier die Ordner und Dateien.

## Ein Plugin aufs Gerät bringen

- **Mit USB:** „Aufs Gerät“ schickt das Plugin an die verbundene Electribe. Danach steht es am Gerät unter BLECH, PLUGINS.
- **Mit der Karte im Rechner:** „Auf die Karte“ schreibt es in den Ordner und legt ihn an, wenn er fehlt. Die App findet die Karte an ihrem Ordner
  `KORG`.
- **Von Hand:** „Herunterladen“ gibt dir die Datei. Lege sie in `KORG/blechtribe/Plugin/`. Der Ordner heißt `Plugin`, ohne s.

Ein Plugin, das neu auf der Karte liegt, ist aus. Schalte es im [Menü BLECH](blech-menu.md#plugins) auf der Seite ACTIVE ein, dann läuft es sofort und bei
jedem Start.

## Ordner

| Ordner oder Datei in `KORG/blechtribe/` | Inhalt |
|---|---|
| `Plugin/<name>.blech` | Ein Plugin mit Beschreibung und Quelltext |
| `Plugin/e2sPlugin.all` | Alle Plugins, die beim Einschalten starten |
| `Plugin/store.a.bin`, `store.b.bin` | Die Werte aus `korg.store` aller Plugins |
| `Plugin/Data/<name>/00.bin` bis `15.bin` | Die Dateien, die ein Plugin mit `korg.file.write` schreibt |
| `Gif/GIF00.E2G` bis `GIF99.E2G` | Bilder für `korg.file.frame` |
| `Media/` | Startbilder (`.bmp`) und Animationen (`.blla`): `loading.blla` läuft beim Laden, `poweroff.blla` beim Ausschalten |
| `settings.a.bin`, `settings.b.bin` | Die Einstellungen des Menüs BLECH, das Gerät merkt sie sich auch ohne Karte |

## Die `.blech`

Die Datei enthält das fertig übersetzte Plugin, dahinter seine Beschreibung und seinen Quelltext. Deshalb lässt sich jede `.blech` im Editor wieder
öffnen.

Die Beschreibung sind die `//`-Zeilen ganz oben im Code. Eine leere `//`-Zeile beginnt einen neuen Absatz. Das Gerät zeigt sie auf der Seite
DESCRIPTION:

```js
// Zählt jeden Druck auf TAP.
//
// Der Stand bleibt nach dem Ausschalten.
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

## Was beim Einschalten passiert

1. Die Electribe liest `e2sPlugin.all`. Ist die Datei beschädigt, startet sie ohne Plugins. Ist nur ein Plugin darin beschädigt, laufen die anderen.
2. Der Rumpf jedes Plugins läuft.
3. Sobald der Hauptbildschirm da ist, kommt `ready`.

Hältst du beim Einschalten EXIT, startet sie ohne Plugins. Das hilft, wenn ein Plugin stört.

**Fremde Plugins:** der Editor vermerkt in der Datei, dass ein Plugin geprobt ist. Fehlt der Vermerk, wartet das Plugin am Gerät auf deine Zustimmung mit WRITE.
Der Vermerk ist ein Hinweis, kein Schutz: jeder kann ihn setzen.

## Bilder

- **`.bmp`:** 128 mal 64 Pixel, 1 Bit je Pixel, unkomprimiert. Gezeichnet wird die dunklere Farbe.
- **`.blla`:** eine Ladeanimation, siehe [Ladeanimation](../hintergrund/ladeanimation.md).
- **`.E2G`:** eine Bildfolge. `tools/gif/gif2e2g.py` macht sie aus einem GIF oder aus mehreren Bildern.

In `Media/` zählen höchstens 64 Dateien je Art, keine Unterordner und keine Namen, die mit einem Punkt beginnen.

## Für Neugierige

Der Aufbau jeder Datei, Byte für Byte, steht in der
[Technik der Plugins](../hintergrund/plugin-technik.md#dateien-auf-der-karte).
