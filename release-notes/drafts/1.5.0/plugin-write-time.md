BLECHTRIBE 1.5.0 und die App 1.5.0.

**Behoben**
- Plugins, die einen Regler oder eine Taste an die Electribe weitergeben, gehen nicht mehr mit TIME aus
  - Was: ein Plugin wie hartBlech, das einen Regler mit `korg.knob` an die Electribe weitergibt, ging bei einem vollen Pattern mit TIME aus. Die Zeit, die die Electribe selbst für den Regler, die Taste, den Part oder das Pattern braucht, zählt jetzt nicht mehr gegen die 5 ms eines Plugins, bis zu 20 ms je Rahmen, die sich alle Plugins teilen.
  - Gut zu wissen: brauchen die Aufrufe eines Plugins in einem Rahmen mehr als 20 ms, geht es weiter mit TIME aus, darunter nicht. Rot, blau und mit Hacktribe.

## English

**Fixed**
- Plugins that hand a knob or a key on to the Electribe no longer stop with TIME
  - What: a plugin such as hartBlech, which hands a knob on to the Electribe with `korg.knob`, stopped with TIME on a busy pattern. The time the Electribe itself takes for the knob, the key, the part or the pattern no longer counts against a plugin's 5 ms, up to 20 ms per frame shared by all plugins.
  - Good to know: a plugin whose calls take more than 20 ms in one frame still stops with TIME, below that it does not. Red, blue and with Hacktribe.
