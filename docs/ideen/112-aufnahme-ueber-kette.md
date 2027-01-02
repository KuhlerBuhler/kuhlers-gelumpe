# 112. Aufnahme läuft über eine Kette in einer Sync Group weiter

Wunsch: eine Melodie über mehrere Patterns aufnehmen. Läuft eine Aufnahme und das Pattern ist gekettet (CHAIN TO) **und** in einer
[Sync Group](../glossary.md#sync-group) mit dem nächsten, wechselt es am Ende wie beim Abspielen, und die Aufnahme läuft im nächsten
Pattern weiter. Das vorige Pattern behält das Aufgenommene, ohne dass man beim Wechsel WRITE drückt. Danach speichert ein WRITE alle
aufgenommenen Patterns.

Status: gebaut (`tools/patch/rec_chain.py`) für Hacktribe, Korg rot und blau. Offen ist der Test am Gerät, Schritte in
[Offene Gerätetests, Abschnitt 8](../geraetetests/offene-geraetetests.md#8-aufnahme-über-eine-kette). Zurück zu den [Ideen](../ideen.md).

Was gilt und wie es gebaut ist: [Patternwechsel, Frage 4](../hintergrund/patternwechsel.md#frage-4-aufnahme-über-eine-kette).
