# Zurück zu Korgs Original

[English](original-zurueck.en.md). Die Anleitung für alle, die BLECHTRIBE (oder [Hacktribe](glossary.md#hacktribe)) wieder von
ihrer Electribe haben wollen, mit Schwerpunkt auf der blauen. Marker wie überall: **gemessen** (am Gerät oder im Emulator,
die Messung ist genannt), **hergeleitet**, **offen**. Am Gerät ist der Weg für die blaue noch nicht gegangen worden, alles
dazu ist im Emulator gemessen.

## Geht das?

**Ja, auch auf der blauen.** BLECHTRIBE ersetzt Korgs Firmware wie ein Update von Korg, über SOFTWARE UPDATE von der
SD-Karte. Der Rückweg ist dasselbe noch einmal mit Korgs unveränderter Datei. Dafür sorgt, was die Installation am Gerät ändert (die [VSB](glossary.md#vsb) ist die Firmware-Datei):

| Behauptung | Marker | Beleg |
|---|---|---|
| Hin (Korgs blaue zu BLECHTRIBE-Synth-Satz) und zurück (Korgs Datei im selben Ordner) schreiben beide nur `[0x020000, 0x220000)`, 512 Löschbefehle und 8192 Programmierungen; Bootloader, Nutzerbereich und PCM-Bank bleiben gleich | gemessen (Emulator) | [Messung 15.10.](messungen/2026-10-15-blaue-electribe.md), Abschnitt SOFTWARE UPDATE der blauen |
| Nach Hin und Zurück ist der ganze 16-MiB-Flash byteweise gleich dem Stand davor, solange BLECHTRIBE dazwischen keine Einstellungen speichert | gemessen (Emulator) | dieselbe Messung |
| BLECHTRIBE-Synth-Satz liest nach der ersten Installation `KORG/blechtribe/System/SYSTEM.VSB`; Korgs unveränderte blaue Datei von dort schreibt Korgs Firmware zurück, Neustart bis zum Hauptbild | gemessen (Emulator) | [Messung 26.10.](messungen/2026-10-26-blech-hacktribe-blau.md), Abschnitt Kartenordner |
| Läuft Hacktribe (auch mit BLECHTRIBE) auf der blauen, nimmt das Update Korgs blaue Datei nur mit dem Kopf des Samplers (Byte `0x12` auf `0x53`, Byte `0x2E` auf `0x24`); unverändert sagt es "Invalid File" und schreibt nichts | gemessen (Emulator) | Messung 26.10., Tabelle Update-Wege |
| Die Einstellungen von BLECHTRIBE liegen in zwei Sektoren des Flashs (`0x7FD000`, `0x7FE000`), die Korgs Firmware nicht beschreibt und kein Update berührt, dazu auf der Karte (`KORG/blechtribe/`); der Patcher fasst den Bootloader nie an | offline (Code) | [Einstellungen im Flash](messungen/2026-11-13-einstellungen-flash.md), [Rettung](rettung.md), [Patcher](patcher.md) |
| Der Weg am echten Gerät: Hin und Zurück über Korgs Update ist am 10.10. auf einem Gerät geübt, mit der roten | gemessen (Gerät, rot) | [Rückweg geübt](messungen/2026-10-10-rueckweg-geuebt.md) |
| Derselbe Weg auf einem echten blauen Gerät, ein Stromausfall mitten im Schreiben, Korgs Update ohne Netzteil | offen | braucht einen Test am Gerät |

Was die Installation also nicht ändert, und was deshalb nichts zum Zurückholen braucht: den Bootloader, den Nutzerbereich im
Flash mit deinen Patterns, die PCM-Bank. Das gilt für den BLECHTRIBE-Satz auf Korgs Synth-Firmware. Mit Hacktribe darunter ändert sich
mehr (anderer Code, Sampler-Firmware auf blauer Hardware), aber auch dort schreibt das Update nur den Firmware-Bereich (Messung 26.10.:
"Rest des Flashs gleich"). Ob die Werks-Patterns und Oszillatoren der blauen nach Hacktribe und zurück alle wieder da sind, ist **offen**.

## Welche Firmware läuft gerade?

Die Seite [Blechy](glossary.md#blechy) im Editor fragt das für dich: `Blechy -> Ich will zurück zu Korgs Original`. Auch der
Firmware Patcher kennt das Ziel `Zurück zum Original`: du sagst ihm, welche Firmware läuft, er nimmt Korgs Datei für deine Farbe, auf der
blauen mit Hacktribe mit dem Kopf des Samplers, und nennt den Ordner. Von Hand:

- **Rot, BLECHTRIBE:** Korgs rote Datei (Sampler) in `KORG/blechtribe/System/`.
- **Blau, BLECHTRIBE ohne Hacktribe** (im Patcher mit Korgs blauer Datei gebaut): Korgs blaue Datei, **unverändert**, in `KORG/blechtribe/System/`.
- **Blau, Hacktribe oder BLECHTRIBE mit Hacktribe:** Korgs blaue Datei **mit Sampler-Kopf**, in `KORG/hacktribe/System/` (läuft Hacktribe) oder
  `KORG/blechtribe/System/` (läuft BLECHTRIBE). Die Seite Blechy und der Patcher machen die Datei aus deiner eigenen von Korg.

Weißt du nicht, welche läuft: BLECHTRIBE zeigt sich im Menü (`Menü -> BLECH -> VERSION`); ohne dieses Menü läuft kein BLECHTRIBE.

## Schritt für Schritt (blaue, BLECHTRIBE ohne Hacktribe)

1. **Karte sichern.** Den ganzen Inhalt der SD-Karte auf den Rechner kopieren.
2. **Korgs Firmware holen.** Bei Korg das System Update 2.02 für die Electribe (blau, nicht Sampler) laden, die Lizenz akzeptieren, die ZIP auspacken.
   Du brauchst daraus die `SYSTEM.VSB`. Blechy zeigt dir den Link, im Patcher lädt die App die Datei mit dem Ziel `Zurück zum Original` selbst von Korg.
3. **Auf die Karte.** Die Datei muss genau `SYSTEM.VSB` heißen (nicht `SYSTEM (1).VSB`) und in `KORG/blechtribe/System/` liegen, fehlende Ordner anlegen.
   Leg sie dort **allein** hin: Korgs Update fragt in diesem Ordner auch nach `BOOT.VSB`, `USER.VSB` und `PCM.VSB`; was dann passiert, ist nicht gemessen.
   In `KORG/electribe/System/` sucht eine laufende BLECHTRIBE nicht, dort bekommst du "Error, No File".
4. **Netzteil anstecken.** Ohne Netzteil sagt die Electribe "Battery Low" und schreibt nichts.
5. **Update starten.** Electribe einschalten, `DATA UTILITY`, MENU, `SYSTEM`, ENTER (Taste MENU), `SOFTWARE UPDATE` (3/3), ENTER, "Are You Sure?" bestätigen,
   "Working..." abwarten (nicht ausschalten), bei "OK. Please Reboot." aus- und wieder einschalten.
   Mit einer älteren BLECHTRIBE, Korgs Original oder EXIT beim Einschalten gibt es keine Gruppen: nach MENU auf
   DATA UTILITY direkt durch die flache Liste zu SOFTWARE UPDATE blättern.
6. **Danach.** Die Electribe läuft mit Korgs Original. Korgs Firmware liest `KORG/electribe/`, nicht `KORG/blechtribe/`. Wer seine Patterns, Samples
   und Exporte von BLECHTRIBE behalten will, kopiert sie von `KORG/blechtribe/` nach `KORG/electribe/` (auf der roten `KORG/electribe sampler/`;
   exportierte Patterns liegen dort in `KORG/blechtribe/Patterns/`).
   Die Patterns im Gerät bleiben (Emulator, am Gerät offen); die Sicherung aus Schritt 1 deckt den Rest ab.

## Blaue mit Hacktribe

Die Datei von Korg geht so nicht durch ("Invalid File"). Die Seite Blechy nimmt Korgs `SYSTEM.VSB` für die blaue, prüft sie gegen Korgs 2.02
(jede andere Datei wird abgelehnt), ändert genau die zwei Kopf-Bytes und speichert das Ergebnis als `SYSTEM.VSB`. Die Datei bleibt auf deinem
Rechner. Dann Schritte 1 und 3 bis 6 von oben, mit dem Ordner der laufenden Firmware. Gemessen im Emulator
([Messung 26.10.](messungen/2026-10-26-blech-hacktribe-blau.md)), am Gerät **offen**.

## ESX-1

Die [ESX-1](glossary.md#esx-1) bekommt ein eigenes OS nur über den [Patcher der ESX-1](esx-patcher.md#die-seite-patcher).
Korgs OS kommt auf demselben Weg zurück, über [ND VerUp](glossary.md#nd-verup) im Bootloader:

1. **Karte sichern.** Den ganzen Inhalt der [SmartMedia](glossary.md#smartmedia)-Karte auf den Rechner kopieren.
2. **Korgs OS holen.** Im Patcher die ESX-1 wählen, Ziel "Zurück zum Original", deine eigenen drei Dateien von Korg
   ablegen (`.BFS`, `.BSS` mit OS 1.02, `.BDS`). Die Seite erkennt Korgs `.BSS` an der SHA-256 und speichert sie
   unverändert als `SYSTEM.BSS`; eine geänderte `.BSS` lehnt sie ab.
3. **Auf die Karte.** `SYSTEM.BSS` in den Hauptordner der Karte, in keinen Unterordner, als einzige `.BSS` dort.
4. **Update starten.** Karte in die ESX-1, PATTERN und STEP EDIT halten und einschalten. Das Display zeigt "ND VerUp" mit
   1/3, 2/3 und 3/3, dann im Wechsel "Complete UpDate" und "Turn OFF Please". Erst dann aus- und wieder einschalten.

| Behauptung | Marker | Beleg |
|---|---|---|
| ND VerUp schreibt Korgs `.BSS` als `SYSTEM.BSS` ins NAND (4224 Programmier- und Löschbefehle), der nächste Start läuft bis zur Hauptschleife | gemessen (Emulator) | [Wortsumme und Ausgleichswort](messungen/2026-12-06-esx-ausgleichswort.md#nd-verup-nimmt-eine-kopie-die-im-letzten-wort-ausgeglichen-ist) |
| Ohne `.BSS` im Hauptordner, mit einer zweiten Kopie von Korgs Datei dort oder mit einer Wortsumme, die nicht 0 ist, steht "FileLdEr IPLMod" da und nichts wird geschrieben; ohne Karte "SMInitEr IPLMod" | gemessen (Emulator) | dieselbe Messung, [Tasten und Startmodi](messungen/2026-11-29-esx-start.md#tasten-und-startmodi) |
| ND VerUp liegt im Bootloader, den kein Patch ändert; es geht also auch, wenn das OS im NAND nicht mehr startet | hergeleitet | [Patcher der ESX-1](esx-patcher.md#ziel) |
| Derselbe Weg an einer echten ESX-1 | offen | braucht einen Test am Gerät |

## Wenn es hängt

Fehlermeldungen und die Fälle "Startabfrage", "00" und "nichts" stehen in [Rettung](rettung.md) und im Editor bei Blechy.
Der [Bootloader](glossary.md#bootloader) bleibt unberührt, deshalb endet ein Update, das nicht durchläuft, in der Regel in der Startabfrage von Korgs Firmware und nicht
im toten Gerät. Ganz ausschließen kann das niemand ([FAQ](faq.md)).

## Offen, braucht ein Gerät

- Den ganzen Weg auf einer echten blauen gehen: BLECHTRIBE ohne Hacktribe, dann Korgs Datei in `KORG/blechtribe/System/`.
- Dasselbe mit Hacktribe oder BLECHTRIBE mit Hacktribe und der Datei mit Sampler-Kopf.
- Ob ein Stromausfall mitten im Schreiben oder eine Karte mit `BOOT.VSB`, `USER.VSB` oder `PCM.VSB` im Ordner etwas anders macht.
- Der Weg zurück auf einer echten ESX-1 über ND VerUp.
