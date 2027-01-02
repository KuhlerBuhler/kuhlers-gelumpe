BLECHTRIBE 1.5.0.

**Behoben**
- Ladeanimation bis zum Ende: war das Laden beim Start schnell fertig, zum Beispiel mit Sample Swap, sprang die Electribe bei etwa der Hälfte der Animation auf den Hauptbildschirm. Jetzt läuft die Animation immer bis 100 %, danach spielt ihre Schluss-Schleife, wenn sie eine hat (bei Blechy das Finale), noch 1 Sekunde, dann kommt der Hauptbildschirm. Die Electribe lädt dabei nicht langsamer, nur das Bild wechselt später. Solange die Animation spielt, tun Tasten, Pads, Regler, Touchpad und MIDI nichts, so öffnet sich kein Menü dahinter; die Ein/Aus-Taste schaltet wie immer aus.

## English

**Fixed**
- Loading animation to the end: when loading at power-on finished quickly, for example with Sample Swap, the Electribe jumped to the main screen about halfway through the animation. The animation now always runs to 100 %, then its end loop, if it has one (Blechy's finale), plays for 1 more second, then the main screen comes. The Electribe does not load slower, only the picture changes later. While the animation plays, keys, pads, knobs, the touch pad and MIDI do nothing, so no menu opens behind it; the power key switches off as always.
