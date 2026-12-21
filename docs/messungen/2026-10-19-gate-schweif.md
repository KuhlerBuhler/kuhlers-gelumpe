# Gate-Schweif: gehaltene Noten auf den Step-Pads (19.10.)

**In 1.4.11 ausgebaut** (Entscheidung 08.12.: der Schweif verwirrt mehr, als er bringt). Ein gebundener Step leuchtet wieder wie in der
Firmware: rot wie jeder eingeschaltete Step, auf dem Pad des gewählten Parts rot und blau (Emulator, Hacktribe und rotes Korg-Original,
Fälle `tie_no_tail_mono` und `tie_no_tail_poly`). Die Seite bleibt als Messung stehen.

Wunsch vom 17.10.: wo eine Note wirklich anfängt, leuchtet der Step voll; dahinter zeigt ein Schweif in anderer Farbe, der
dunkler wird, wie weit die Note spielt. Gebaut und im Emulator geprüft ([Hacktribe](../glossary.md#hacktribe)), am Gerät nicht. Nur auf den Sampler-Builds,
zusammen mit den Akkorden in Pink ([Poly-Pads](2026-10-19-poly-pads-pink.md)).

## Wie lang eine Note spielt (Emulator, MIDI-Ausgang, 120 BPM, ein Step 125 ms)

- Das Gate eines Steps geht von 0 bis 96, 96 ist ein ganzer Step: Gate 48 endet nach 70 ms, 72 nach 100 ms, 96 nach 130 ms.
- 127 ist TIE. Folgt ein eingeschalteter Step mit derselben Note, spielt sie durch: Note aus und wieder an fallen auf dieselbe
  Zeit, bis zum letzten Step der Kette, der mit seinem eigenen Gate endet. Mit einer anderen Note auf dem nächsten Step beginnt
  dort eine neue Note, auf einen leeren Step folgt nichts (die Note endet nach einem Step).
- Länger als ein Step wird eine Note also nur über TIE-Ketten. Genau die zeigt der Schweif.

## Was die Pads zeigen (`tools/patch/pad_colors.py`)

- SEQUENCER-Modus, der gewählte Part: eine Note auf einem Step ist gebunden, wenn der Step davor eingeschaltet ist, TIE hat und
  dieselbe Note hält. Ein Step, auf dem keine Note neu anfängt, aber gebundene Noten weiterklingen, ist Schweif. Er leuchtet in
  Pink (der Farbe, die neben PAD COLOR und SELECT COLOR übrig ist, wie die Akkorde). Eine Note über L Steps gibt ihrem k-ten Step
  hinter dem Trigger (L - k) / L der Helligkeit, der Schweif läuft also über die Länge der Note aus. Klingen auf einem Step mehrere
  gebundene Noten (Poly), addieren sich ihre Anteile, höchstens bis zur vollen Helligkeit. Der Anteil geht auf der nächsten
  Helligkeitsstufe von LED DIMMING raus (255, 96, 47, 23, 11 von 255; die Grenze zwischen zwei Stufen ist ihr geometrisches Mittel),
  nie unter Stufe 1: bei langen Bindungen fielen die letzten Pads sonst auf 31 oder 15 und sahen am Gerät aus wie aus (Meldung
  eines Testers, 08.12.). Der Trigger bleibt, wie die Firmware ihn zeigt. Gezählt werden höchstens 16 Steps vor und hinter dem Step.
- Läuft der Cursor über einen Schweif-Step, zeigt das Pad die Überlagerung wie sonst auch.
- Die Firmware schickt beim Ändern eines Steps nur dessen Pad. Deshalb gehen bei jedem Pad, das sie schickt, die anderen Pads
  noch einmal raus, wenn sich ihr Schweif geändert hat, auch die davor: ein Step mitten in einer Bindung ändert die Länge der
  ganzen Note.
- Mit EXIT beim Einschalten zeigt die Firmware alles wie immer.

## Geprüft (`tools/emu/menu_cases.py`, `tie_cases`)

Steps 1 bis 5 eine gebundene Note: Trigger wie die Firmware, dann 255, 96, 96, 47 in Pink (Anteile 203, 152, 101, 50). Step 7
mit TIE auf eine andere Note: zwei Trigger. Step 10 mit TIE auf einen leeren Step: kein Schweif. TIE nachträglich auf Step 12
gesetzt und das Pad zweimal gedrückt: Step 13 zeigt den Schweif. Poly, eine Note über Steps 1 bis 4, eine zweite über 3 bis 6:
Step 2 bei drei Vierteln (255), Step 3 ist Trigger, Step 4 voll (ein Viertel plus drei Viertel), Steps 5 und 6 bei der Hälfte und
einem Viertel (96, 47). Eine Note über 8, 12 und 16 Steps: der letzte Schweif-Step bei 23, 23 und 11, also nie unter Stufe 1
(vorher 31, 20 und 15). Bindung über 8 Steps, Step 4 ausgeschaltet: Steps 2 und 3 gehen auf die neue Länge 3 (255, 96), vorher
blieben sie bei der alten. EXIT beim Einschalten: alles rot wie in der Firmware.
