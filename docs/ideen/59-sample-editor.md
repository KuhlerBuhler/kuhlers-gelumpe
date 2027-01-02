# 59. Sample-Editor am Gerät

Status: teilweise gebaut. Am Gerät: die Wellenform beim Schneiden (rot), REVERSE und DECLICK in SAMPLE EDIT. Am Rechner: der [Sample-Editor](../sample-editor.md) der App. Der Rest ist offen. Zurück zu den [Ideen](../ideen.md).

Wunsch: Ein Sample am Gerät bearbeiten, ohne Rechner. Das Sample kommt ins RAM, dort wird es geschnitten,
normalisiert, umgedreht, ein- und ausgeblendet, danach geht es zurück auf seinen Platz.

## Was wir wissen

| Aussage | Status |
|---|---|
| Über `0xC1010000` bis `0xC4000000` (rund 47 MiB) hat die Firmware beim Spielen nur einen 4-KiB-Block angefasst, einen Task-Stack bei `0xC274E000` | gemessen am Gerät ([RAM frei](../messungen/2026-10-22-ram-frei.md)) |
| Import und Export nutzen einen Arbeitspuffer von 26 MiB, `0xC0D3A940` bis `0xC273AA40`. Er liegt zum großen Teil im gemessenen Bereich, Import und Export liefen bei der Messung nicht | gemessen im Emulator ([Systemspeicher](../messungen/2026-10-08-systemspeicher-offline.md)) |
| Darüber, von `0xC273AA40` bis `0xC4000000`, bleiben rund 24,8 MiB, die auch Import und Export nicht als Puffer nutzen (bis auf den Stack bei `0xC274E000`) | hergeleitet |
| Die Samples spielt der [DSP](../glossary.md#dsp) aus seinem eigenen Speicher; wie sie beim Start dorthin kommen, ist nicht gemessen | hergeleitet ([DSP, erster Blick](../hintergrund/dsp-erster-blick.md)) |
| Name und Tune eines Samples lassen sich im RAM ändern | gebaut (Seite Samples, nicht in der Navigation, [Gerätekarte](../geraetekarte.md)) |

## Wege

| Weg | Aufwand |
|---|---|
| **Über die Karte:** das Sample als Datei von der Karte ins RAM lesen (Dateifunktionen der Firmware, siehe [Virtuelle SD-Karte](../hintergrund/virtuelle-sd.md)), bearbeiten, als neue Datei schreiben und über den Importweg der Firmware auf einen Platz laden | mittel: Lesen, Schreiben und Import sind einzeln im Emulator gemessen, die Kette nicht |
| **Direkt aus dem DSP:** die PCM-Daten über den [Host-Port](../glossary.md#host-port) aus dem DSP holen und wieder hineinschreiben | groß: wo und wie der DSP ein Sample ablegt, ist nicht gemessen ([DSP, erster Blick](../hintergrund/dsp-erster-blick.md)) |

Bearbeiten lässt sich im RAM ohne Eile: ein Sample in voller Länge passt mehrfach in den freien Bereich, ein Rückgängig
ist damit eine Kopie.

## Offen

- Wohin der Editor im Menü gehört: zu SAMPLE EDIT der Firmware oder als eigener Punkt in BLECH.
- Ob der Arbeitspuffer frei ist, solange kein Import läuft. Dann reichen auch die 26 MiB darin, sonst nur der Bereich darüber.
- Die offenen Punkte der [RAM-Messung](../messungen/2026-10-22-ram-frei.md): der Stack bei `0xC274E000` und ein langer Lauf.

## Wellenform beim Schneiden (rot)

Gebaut für die rote (Korg und [Hacktribe](../glossary.md#hacktribe)), im Emulator gemessen, am Gerät offen: SAMPLE EDIT zeigt auf START POINT, END POINT
und LOOP START POINT das Sample mit Markern, auf dem Hauptbildschirm zeigt das Fenster SAMPLE START, wo das Sample einsetzt. Das Bild zoomt
mit START und END mit. DECAY/RELEASE zeigt, wie der Ton ausklingt, auf der roten und an Oszillatoren der blauen. OSC EDIT zeigt an einer Welle ihre Form, auf beiden. Aufbau und Zahlen: [Wellenform beim Schneiden](../messungen/2026-12-24-sample-wellenform.md).

Für die eigenen Samples der blauen fehlt:

- Ihr SAMPLE EDIT gehört zur Laufzeit von `user-samples`, nicht zu Korgs Bildschirm 38; die Seiten und Punkte liegen dort.
- Eigene Adressen für die Sample-Tabellen und das Lesen aus dem [DSP](../glossary.md#dsp).

## Time-Stretch am Gerät

Das Tempo eines Samples ändern, ohne dass sich die Tonhöhe ändert (etwa ein 128-BPM-Loop auf 145 BPM). Pitch ändert heute
die Abspielgeschwindigkeit, Tonhöhe und Länge ändern sich dabei gemeinsam. Ob ein Regler oder das BPM den Faktor vorgibt:
Tempo ohne Tonhöhe ist der eigentliche Time-Stretch (Urteil).

Gedacht ist eine manuelle Bedienung: SHIFT + EDIT-Regler streckt oder staucht das Sample im Pattern, bedient wie Pitch.
Am Regler drehen und sofort hören heißt Stretch in Echtzeit im [DSP](../glossary.md#dsp), die schwerste Stufe.

### Reihenfolge

1. **Offline mit manuellem Faktor:** SHIFT + Regler stellt den Faktor ein (etwa 85 bis 115 %), das Gerät rechnet das Sample
   einmal neu und spielt die neue Fassung.
2. **Offline mit BPM:** Ausgangs- und Zieltempo statt Faktor, im Sample-Editor (dem Sample-Editor).
3. **Live:** der Loop folgt beim Spielen dem Tempo oder dem Regler, wie die Stretch-Parts der Electribe SX. Braucht
   Rechenzeit im DSP.

Stand der Untersuchung ([Time Stretch](../messungen/2026-11-17-time-stretch.md)): offline auf dem ARM ist ein
WSOLA-Verfahren in Festkomma machbar, live ohne DSP-Patch nicht in brauchbarer Qualität, live mit DSP-Patch unklar, weil
offen ist, ob bei vollem Pattern Rechenzeit frei ist. Ob Stufe 1 und 3 auf dem Gerät gehen (Qualität, Rechenzeit,
Speicher), ist nicht geprüft.
