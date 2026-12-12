# Boot-Menü: eine Firmware von der Karte nur im RAM starten

Hintergrund zum [Boot-Menü](../glossary.md#boot-menü) der Laufzeit (`tools/patch/script_bootmenu.s`): wer MENU beim Einschalten hält, kann eine Firmware-Datei von der Karte starten, ohne sie aufzuspielen. Der Flash bleibt dabei unberührt, der nächste Start kommt wieder aus dem Flash.

Beleg-Wörter: **gemessen im Emulator** (`tools/emu/boot_menu_cases.py`), **hergeleitet** (aus gelesenem ARM-Code und dem Datenblatt des AM1808), **offen** (am Gerät nicht versucht). Am Gerät öffnet sich das Menü (rote Einheit, gelesen über den Zustand); die Anzeige mit `e2sSample.all` auf der Karte ist dort noch nicht getestet.

## Bedienung

- **Öffnen:** MENU allein beim Einschalten halten. MENU zusammen mit EXIT öffnet nichts, EXIT ist der [Notschalter](../patcher.md#notschalter). Ohne MENU läuft der Start wie immer. Gemessen im Emulator.
- **Liste:** `START FROM CARD` zeigt die Dateien mit der Endung `.VSB` (Groß- und Kleinschreibung egal) aus `KORG/blechtribe/System`, bis zu 16, also auch die `SYSTEM.VSB` dort. Ordner, versteckte Dateien (Punkt vorn, etwa die 4 KB großen macOS-Dateien `._SYSTEM.VSB`) und andere Endungen wie `ORIGINAL.BIN` fehlen. Rad und EDIT wählen. Gemessen im Emulator.
- **Über USB auf die Karte:** der Patcher der App legt eine geprüfte Kopie unter einem Namen als `<NAME>.VSB` in diesen Ordner und löscht sie dort wieder ([Patcher](../patcher.md#speichern-und-danach), SysEx `0x67` PLUGIN BEGIN mit Bit 31 im Offset, Liste `0x75` FOLDER LIST). Gemessen im Emulator. Ohne App: `python3 tools/device/usbfile.py boot put NAME DATEI.VSB`, `boot list`, `boot delete NAME`.
- **Starten:** MENU fragt `Are You Sure ?`, WRITE lädt die Datei, EXIT geht zurück zur Liste.
- **Abbrechen:** EXIT in der Liste startet die Firmware aus dem Flash wie immer.
- Fehlt der Ordner oder liegt keine VSB darin, steht 1,5 s `NO FIRMWARE ON CARD`, dann läuft der Start weiter. Gemessen im Emulator.
- **Ladebalken:** Liegt `e2sSample.all` auf der Karte, wartet der Ladebalken (Patch `load-bar`) schon vor dem Menü auf das Laden und schickt so lange nichts ans Display, das Startbild bliebe stehen. Solange das Menü offen ist, setzt es diese Erwartung aus und stellt sie beim Schließen wieder her. Gemessen im Emulator (`menu_draws_with_samples_on_card`).

## Was geprüft wird, bevor etwas überschrieben wird

Jeder Fehler vor dem Sprung zeigt kurz eine Meldung und startet dann die laufende Firmware weiter, das Abbild im RAM ist dabei unverändert (gemessen im Emulator):

| Fall | Meldung |
|---|---|
| Karte liest nicht | `CARD READ ERROR` |
| Datei nicht genau `0x200100` Byte (Kopf `0x100` plus 2 MiB) | `FILE HAS WRONG SIZE` |
| Kopf (`0x00` bis `0x27`) nicht der einer roten Sampler-Firmware, etwa eine blaue VSB | `WRONG FIRMWARE FILE` |
| die ersten `0x80` Byte des Abbilds (Vektoren und Startcode) anders als im laufenden Abbild | `WRONG FIRMWARE FILE` |

Die ersten `0x80` Byte sind bei Hacktribe 2.02, Korgs roter 2.02 und BLECHTRIBE gleich. Gemessen an den drei Dateien.

## Der Weg in die neue Firmware

1. Die Datei wird ganz in freien RAM gelesen (`0xC3C00000`), nicht über das laufende Abbild. Das dauert im Emulator rund 4,75 s, auf dem Display steht `LADE...` bzw. `LOADING...`. Gemessen im Emulator.
2. Der Sprung wartet, bis alle Tasten los sind. Sonst sähe die neue Firmware eine gedrückte Taste.
3. Der Sprung wartet, bis die Leitung zum Panel still ist: Sendepuffer von UART0 leer (`0xC033E648`, `+0x14`) und das letzte Byte draußen (LSR TEMT), geprüft mit gesperrten Interrupts, höchstens 200 Ticks. Das Panel nimmt Nachrichten zu 5 Byte. Brach der Sprung eine Nachricht nach dem ersten Byte ab, las die neue Firmware die Antwort auf ihre Versionsfrage falsch und begann das Panel-Update ([Panel-Controller](panel-controller.md)); im Emulator bei 3 von 6 WRITE-Zeitpunkten (`jump_between_panel_messages`). Gemessen im Emulator. Ob das echte Panel nach einer halben Nachricht ebenso aus dem Takt kommt, ist offen.
4. Ein kleiner Stub läuft aus freiem RAM (`0xC3E10000`) mit eigenem Stack. Er sperrt die Interrupts und legt die Geräte still, die sonst während des Kopierens in das alte Abbild schreiben oder springen würden (Liste unten). Dann kopiert er die 2 MiB nach `0xC0000000`, schreibt den Daten-Cache zurück, leert den Befehls-Cache und springt auf den Reset-Weg `0xC0000070`.
5. Die neue Firmware startet von dort wie nach dem Bootloader: Panel-Austausch, gehaltene Tasten, DSP-Start. Der DSP wird beim Start neu gesetzt und neu geladen, er kann den DDR des ARM nicht schreiben. Hergeleitet.

Im Emulator springt der Start genau einmal auf `0xC0000070`, die gewählte Datei steht im RAM, Bildschirm 1 kommt, und der Flash bekommt auf dem ganzen Weg keinen Lösch- oder Schreibbefehl. Auch ein Rad, das während des Starts gedreht wird, hält ihn nicht an. Gemessen im Emulator.

Der Emulator hat keinen Cache und keine echten Geräte hinter den Registern. Ob Cache-Behandlung, Panel-Austausch nach dem Sprung, USB und die Ladezeit am Gerät so laufen, ist **offen**.

### Stillgelegte Register (Ausnahme zu Regel 4)

[Regel 4](../patcher.md#regeln) verbietet Patches eigene Schreibzugriffe auf Hardware-Register. Der Stub ist die einzige Ausnahme: nach ihm läuft keine Zeile der alten Firmware mehr, es gibt also keine Firmware-Funktion, die das tun könnte. Er schreibt genau diese Werte:

| Gerät | Register | Wert |
|---|---|---|
| AINTC | GER, HIER | 0 |
| AINTC | ECR1 bis ECR4, SECR1 bis SECR4 | alle Bits |
| Timer64P0 bis P3 | TCR, TGCR | 0 |
| Timer64P0 bis P3 | INTCTLSTAT | `0x00020002` |
| UART0 (Panel), UART1 (MIDI), UART2 | IER | 0 |
| UART0 bis 2 | FCR | 7 (FIFOs leeren) |
| SPI0, SPI1 | SPIINT0 | 0 |
| MMC/SD0 | MMCIM | 0 |
| GPIO | BINTEN | 0 |
| USB0 | CTRLR | 1 (Reset) |
| EDMA3 CC0 | EECR, EECRH, IECR, ICR | alle Bits |
| EDMA3 CC1 | EECR, IECR, ICR | alle Bits |

Der Watchdog ist auf dem Gerät nicht scharf (Timer64P1 läuft als normaler Zähler). Hergeleitet aus den Registerwerten im Emulator.

## Startphase (Ausnahme zu Regel 1)

Das Boot-Menü hängt am frühen Haken `script_early_hook` (vor dem Laden von `e2sSample.all`), also hinter allen [Rettungswegen](../patcher.md#startablauf-und-warum-er-tabu-ist), und vor allem, was im Start schreibt (Startbild in den Flash, Ordner übernehmen). Es steht als `startPhase`-Eintrag in `tools/patch/script_hooks.py`. Ohne MENU kehrt `bootmenu_start` sofort zurück.

## Speicher

- Zustand: `MG_WORK + 0xE00` (`0xC0190E00`, 0x100 Byte).
- Liste, Pfad und Dateiobjekt: `0xC3BF0000`.
- Datei: `0xC3C00000` bis `0xC3E00100`, Stub `0xC3E10000`, Stack bis `0xC3E20000`.

Der hohe Bereich teilt sich den RAM mit dem [Sample-Swap](sample-swap.md); das Boot-Menü ist vor dessen Start fertig.
