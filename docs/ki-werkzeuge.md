# Stem Extractor und Sample Generator

Deutsche Version | [English version](ki-werkzeuge.en.md)

Zwei Seiten der App im Bereich Sample Manager. Der Stem Extractor zerlegt einen Song in einzelne Spuren. Der Sample Generator macht
aus einer Beschreibung einen Sound. Beide laufen am Computer und auf dem Android-Handy und rechnen auf deinem Gerät: Songs,
Beschreibungen und Ergebnisse verlassen es nicht.

## Ein Modell laden

Die App nimmt das Modell, das am besten zu deinem Gerät passt. Ist es noch nicht da, fragt sie beim ersten "Extrahieren" oder
"Generieren", ob sie es herunterladen soll, und macht danach gleich weiter. Ab dann geht alles ohne Verbindung. Ein abgebrochener
Download geht dort weiter, wo er aufgehört hat. Mit "Modell wechseln" nimmst du ein anderes oder löschst eines. Beim Sample Generator auf dem
Handy gibt es nur ein Modell, dort steht "Modell löschen" unten auf der Seite.

| Modell | Wofür | Download | Arbeitsspeicher |
|---|---|---|---|
| 2 Spuren | Gesang und Begleitung | 70 MB | ab 4 GB |
| 4 Spuren | Gesang, Schlagzeug, Bass, Rest | 140 MB | ab 4 GB |
| 5 Spuren | wie 4 Spuren, dazu Klavier | 174 MB | ab 8 GB |
| Effekte | einzelne Sounds, Schläge, Geräusche | 1,6 GB, sonst 2,3 GB, Handy 1,1 GB | ab 8 GB, Handy ab 4 GB |
| Musik | Melodien, Akkorde, Loops | 1,6 GB, sonst 2,3 GB | ab 8 GB |
| Groß | Sounds und Musik | 4,8 GB, sonst 6,4 GB | ab 16 GB |

Beim Sample Generator gilt die erste Größe für Macs mit Apple-Chip ab macOS 15, die zweite für alle anderen Computer.
Auf dem Handy gibt es "Effekte". Beim ersten Sound legt der Sample Generator noch Zwischendateien an: auf dem Handy 1 GB, auf einem
Computer der zweiten Größe 1,7 GB, bei "Groß" 5,4 GB. Zum ersten Modell jeder Seite
kommen am Computer 50 bis 80 MB für Python und die Programme, mit denen es rechnet, auf dem Handy 3 bis 14 MB.

| System | Stem Extractor | Sample Generator |
|---|---|---|
| Mac mit Apple-Chip | ab macOS 14 | ab macOS 12 |
| Mac mit Intel | ab macOS 13 | nein |
| Windows (64 Bit) | ja | ja |
| Linux (64 Bit, x86) | ja | ja |
| Android (64 Bit) | ja | ja |

## Stem Extractor

Zieh einen Song auf die Seite oder wähl ihn aus, bis zu 10 Minuten lang, und drück "Extrahieren". Danach liegen die Spuren untereinander, mit Lautstärke, Stummschalter und
Wellenform. "Mix speichern" speichert, was du gerade hörst, der Pfeil neben einer Spur nur diese Spur. Beide öffnen dasselbe [Fenster wie im Editor](sample-editor.md#speichern): auf die
Electribe, in den Emulator, in einen Katalog oder als WAV. Die Schere öffnet eine Spur im [Editor](sample-editor.md), dort schneidest du sie und bringst sie auf die Electribe.

Gemessen auf einem Mac mit M5 und 32 GB, ein Song von 4 Minuten:

| Modell | Rechenzeit | Arbeitsspeicher |
|---|---|---|
| 2 Spuren | 4,9 s | 1,0 GB |
| 4 Spuren | 9,6 s | 1,6 GB |
| 5 Spuren | 10,8 s | 1,9 GB |

## Sample Generator

Wähl "One-Shot" oder "Loop". Danach fragt die App Seite für Seite, was es sein soll, in welchem Stil und wie es klingt: antippen,
"Weiter". Auf jeder Seite steht am Ende ein Feld für eigene Wörter, am besten auf Englisch. Beim Loop kommt das Tempo dazu, die Dauer passt die App an: beim Loop auf vier Takte. Aus
der Auswahl macht sie die englische Beschreibung für das Modell. Mit "Selbst schreiben" siehst und änderst du diese Beschreibung.

"Generieren" macht vier Sounds, jeder klingt anders. Stille am Anfang und am Ende wird abgeschnitten, ein Sound kann deshalb kürzer
sein als die gewählte Dauer. Die neuesten stehen auf der letzten Seite darunter, alle zusammen findest du mit "Alle anzeigen" auf der Seite
"Generierte Samples", mit Suche. Dort hörst du sie an oder löschst sie. Die Schere öffnet einen Sound im [Editor](sample-editor.md), von dort
bringst du ihn auf die Electribe. Hinter den drei Punkten legst du ihn in einen [Katalog](sample-catalog.md), speicherst ihn als WAV, machst
mit "Mehr davon" vier weitere oder übernimmst seine Beschreibung.

One-Shots macht das Modell "Effekte", Loops das Modell "Musik", "Groß" macht beides. Auf dem Handy läuft nur "Effekte", Loops gibt es
dort deshalb nicht.

Die Wörter stehen in `src/sound-words.mjs`, ihr Aufbau folgt der
[Anleitung von Stability AI](https://github.com/Stability-AI/stable-audio-3/blob/main/docs/guides/prompting.md).

Gemessen auf einem Mac mit M5 und 32 GB:

| Modell | Dauer des Sounds | Rechenzeit | Arbeitsspeicher |
|---|---|---|---|
| Effekte | 5 s | 1,0 s | 1,8 GB |
| Musik | 10 s | 1,3 s | 1,9 GB |
| Groß | 30 s | 4,6 s | 4,7 GB |

## Wo alles liegt

Im Datenordner der App unter `ai`: die Modelle in `files`, Python in `runtime`, Songs und Sounds in `results`. Auf dem Mac ist das
`~/Library/Application Support/`, unter Windows `%LOCALAPPDATA%`, unter Linux `~/.local/share/`, jeweils im Ordner der App.

## Lizenzen

Der Stem Extractor nutzt Spleeter von Deezer (MIT-Lizenz). Der Sample Generator nutzt Stable Audio 3 von Stability AI: Die Stability AI Community
License erlaubt die Nutzung bis zu einem Jahresumsatz von 1 Million US-Dollar kostenlos. Wer mit den Sounds Geld verdient, meldet sich
vorher bei [Stability AI](https://stability.ai/community-license) an. Die App zeigt die Lizenz vor dem ersten Download. Alle Quellen
stehen in [NOTICE](../NOTICE).
