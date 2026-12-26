BLECHTRIBE 1.5.0.

**Behoben**
- Ladeanimation ohne Karte: steckte keine Karte in der roten Electribe (Korgs Original mit BLECHTRIBE) oder fehlte `e2sSample.all`, zeigte der Start Korgs Ladebalken statt der Animation. Jetzt spielt die Animation auch, während die Electribe ihre Samples aus dem Flash lädt, nach denselben Regeln wie mit Karte. Ohne `e2sSample.all` spielt dort immer Blechy, eine eigene `loading.blla` erst mit der Sample-Datei auf der Karte. Mit Hacktribe lädt der Start ohne Karte nichts, dort ändert sich nichts.

## English

**Fixed**
- Loading animation without a card: with no card in the red Electribe (Korg's original with BLECHTRIBE) or no `e2sSample.all`, the start showed Korg's loading bar instead of the animation. The animation now plays while the Electribe loads its samples from the flash too, by the same rules as with a card. Without `e2sSample.all` it is always Blechy there; your own `loading.blla` plays once the sample file is on the card. With Hacktribe the start loads nothing without a card, so nothing changes there.
