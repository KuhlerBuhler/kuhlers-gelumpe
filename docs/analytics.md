# App-Analyse: Betrieb und Freigabe

Stand: 2. Januar 2027 für Ereignisse, Einwilligung und Build-Konfiguration, der Betriebsstand trägt seine eigenen Prüfdaten. Diese Seite beschreibt die optionale Analyse der App-Funktionen und die nötigen Schritte vor ihrer Aktivierung. Die [Datenschutzerklärung](datenschutz.md) beschreibt die tatsächlichen Datenwege der Website und App. Die [Anbieterkennzeichnung](impressum-entwurf.md) ist gesondert zu vervollständigen.

## Umfang

Die App sendet gezielt definierte Ereignisse zu geöffneten Bereichen, öffentlichen Katalogeinträgen, Verarbeitungsschritten und Übertragungswegen. Sie nutzt einen direkten Aufruf der PostHog Capture API in der EU, keinen automatisch erfassenden PostHog-Browser-SDK. Keine Sitzungsaufzeichnung, automatische Klickerfassung, Werbeverknüpfung oder Analyse von Sample-, Firmware- und Pattern-Inhalten ist Teil dieser Integration.

Download angefordert, erfolgreich geschriebene Datei, USB-Übertragung und tatsächliche Verwendung auf dem Gerät sind unterschiedliche Aussagen. Ein gewöhnlicher Browserdownload hat keinen verlässlichen Abschlussnachweis. Ein bestätigter USB-Schreibvorgang ist noch kein Beleg für das Installieren oder Spielen eines Plugins.

Die Ausbaustufe beobachtet keine physisch gespielten Pads, Noten oder tatsächlich verwendeten MFX auf dem Gerät. Eine solche spätere Spielstatistik benötigt einen eigenen Datenweg, einen beschriebenen Zweck und eine eigene unabhängig wählbare Einwilligung. Ohne App gibt es keine Geräteerfassung.

## Sichere Ausgangslage

Die eingecheckte Konfiguration ist ausgeschaltet und enthält keinen echten Projektschlüssel. Die Analyse wird nur verfügbar, wenn die freigegebene Build-Konfiguration vollständig ist. Vor Zustimmung wird keine Analysekennung erzeugt und keine Analyseanfrage gesendet. Ablehnen und späterer Widerruf müssen weiterhin eine normale App-Nutzung erlauben.

Das betrifft die neue Analyse, nicht sämtliche Netzwerkanfragen der App. Die öffentliche Website benötigt ihren Host; Release-/Downloadfunktionen und die Discord-Serveransicht haben eigene Verbindungen. Diese müssen in den endgültigen Hinweisen anhand der tatsächlich ausgelieferten Version beschrieben werden.

## Geprüfter Betriebsstand

Das PostHog-Projekt heißt GELUMPE, hat die Projekt-ID `407385` und liegt in der EU Cloud. Die folgende Konfiguration wurde am 19. Dezember 2026 im Dienst geprüft. Diese Einstellungen liegen bei PostHog; ein Git-Merge übernimmt oder überwacht sie nicht automatisch.

| Einstellung | Geprüfter Wert |
| --- | --- |
| App-Konfiguration im Repository | Analyse ausgeschaltet; kein echter Projektschlüssel eingecheckt |
| Einwilligungsdialog | Nur bei vollständiger, freigegebener Analysekonfiguration; zunächst keine Auswahl |
| Ereignisse | Direkte Capture API; keine automatische Klickerfassung, Web Vitals, Dead Clicks oder Heatmaps |
| Sitzungsaufnahmen | Ausgeschaltet |
| Personenprofile | Werden mit dieser Integration nicht angelegt |
| IP und Ort | IP-Verwerfen eingeschaltet; zuerst GeoIP, danach die Länderbegrenzung; nur der Ländercode bleibt in Analyseereignissen |
| Externe KI-Dienste und internes KI-Training | Ausgeschaltet; zusätzliche Desktop-Beta-Bedingungen nicht angenommen |
| Ereignisaufbewahrung | Explizit ein Jahr; monatliche Löschung ganzer Monate, laut aktueller Anbieterbeschreibung bis etwa zwei Monate länger |
| Ereignissicherungen und Pipeline-/Abfrageprotokolle | Anbieter nennt etwa zwei Wochen für Ereignissicherungen, 90 Tage für Pipeline-Protokolle und drei Monate für Abfrageprotokolle ([PostHog-Datenspeicherung](https://posthog.com/docs/privacy/data-storage)) |
| Begründung der Aufbewahrung | Zeitliche und saisonale Vergleiche der App-, Katalog- und Übertragungsnutzung |
| Auswertungen | Nur der Betreiber als Organisationsmitglied; Dashboard nicht öffentlich freigegeben |
| Vertrag | AV-Vertrag mit PostHog Inc. abgeschlossen; Status im Dienst `Signed` |
| Kosten | Kostenloser Tarif; eine Million Analytics-Ereignisse pro Monatszyklus als Nutzungsgrenze; kein kostenpflichtiges Upgrade |

Die synthetische Capture-Prüfung mit dem vorhandenen App-Client ergab elf angenommene und anschließend gespeicherte Testereignisse. IP, Stadt, Koordinaten, zusätzliche GeoIP-Testfelder sowie verschachtelte Profilfelder waren in den gespeicherten Testdaten nicht vorhanden; die automatische Länderzuordnung und manuelle Korrektur blieben erhalten. Es entstanden keine Personenprofile. Die Testereignisse tragen den Präfix `gelumpe_setup_test_` und werden von den auf konkrete App-Ereignisnamen begrenzten Auswertungen nicht mitgezählt. Es wurden dabei keine echten USB-/SD-Übertragungen ausgeführt.

Sieben lokale Chrome-Browsertests und 19 Analyse-/Konfigurationsprüfungen waren erfolgreich. Der Browserlauf fing Anbieteranfragen ab und prüfte unter anderem Ablehnen, Schließen ohne Zustimmung und Widerrufen, einschließlich gespeicherter Ablehnung nach Neuladen. Der Capture-Lauf prüfte getrennt davon den echten Anbieter-Datenweg. Eine Prüfung der ausgelieferten Desktop-/Mobilfassung und ihrer Browser-/Netzwerkbedingungen ist damit nicht ersetzt.

Das private Dashboard enthält eine tägliche Nutzungskurve, Katalogaufrufe, Transferergebnisse nach Weg, Länder und Ergebnisse einzelner App-Schritte. Die SQL-Auswertungen sind fest auf die letzten 30 Tage begrenzt; ein Dashboard-Datumsfilter ändert dieses Fenster nicht. Kennungen zählen teilnehmende Installationen, keine sicher eindeutigen Personen.

### Hosting, Protokolle und Sicherungen

Die Betriebsprüfung vom 19. Dezember 2026 unterscheidet folgende Datenwege:

| Bereich | Nachgewiesener Stand | Noch offen |
| --- | --- | --- |
| Website | GitHub-Pages-Konfiguration mit eigener Domain und HTTPS; Auslieferungsantwort von GitHub | Zuständige Vertragsgesellschaft, Anbieterprotokolle, Fristen und Drittlandgarantien |
| Kontodienst | Eigener Server im Privathaushalt des Betreibers in Oederan, Deutschland, vom Betreiber bestätigt; nginx und Interface, öffentliche API über Cloudflare | Cloudflare-Verträge, Anbietereinstellungen und Übermittlungsgrundlagen |
| nginx-Zugriffslogs | Konto-/Sonderanfragen aktiv minimiert auf Zeitpunkt, feste Routenklasse, Status und Dauer; keine vollständige Zweitkopie; andere Anfragen weiterhin `combined` | Tägliche Rotation mit bis zu 14 Archivständen, sonntags werden Logdateien geleert |
| nginx-Fehlerlogs und Archive | Fehlerlogs separat, können Anfrageadressen enthalten; tägliche Rotation mit bis zu 14 Archiven | Sonntags werden die Logdateien geleert |
| Prozessausgaben | PM2-Dateien für Interface, STDB und Cloudflare-Verbindung | Wöchentliche Leerung am Sonntag durch den n8n-Wartungslauf |
| Kontodaten | Lokale STDB-Tabellen für Profile und Sitzungen; Profile bis Kontolöschung, Sitzungen 30 Tage gültig und zugriffs-/anmeldeabhängig bereinigt | Löschlauf für unbenutzte abgelaufene Datensätze und Inaktivitätskonzept |
| Sicherungen | Kein Konto-Backupjob nachgewiesen; alter Backupordner ohne Kontotabellen; Betreiber bestätigt keine externen Sicherungen des Kontodienstes | Sicherungskonzept, Wiederherstellungstest und Löschbehandlung festlegen |

Die aktive Zugriffskonfiguration wurde am 19. Dezember 2026 nach erfolgreicher Syntaxprüfung ohne Neustart neu geladen. Die ursprüngliche Konfiguration wurde vorab gesichert. Die bisherige unbedingte globale Logdirektive wurde durch zwei gegenseitig ausschließende Ziele ersetzt. Die Erkennung nutzt ursprüngliche Anfrageadresse und Referrer; unbekannte oder vorsorglich minimierte Anfragen erhalten eine feste Routenklasse. Nicht betroffene Anfragen bleiben im normalen Zugriffslog.

Die öffentliche Live-Prüfung mit sechs künstlichen Konto-/Sonderanfragen bestätigte das minimale Schema und keine Testwerte im minimalen oder normalen Zugriffslog. Eine zusätzliche normale Anfrage blieb im normalen Log. Website und nicht angemeldete Sitzungsabfrage antworteten korrekt; eine vollständige Discord-Anmeldung wurde dabei nicht durchgeführt. Der nginx-Hauptprozess blieb bestehen. Dateirechte und Einbeziehung der neuen Logdatei in die vorhandene Rotation wurden geprüft; die nächste tatsächliche zeitgesteuerte Rotation der neuen Datei ist damit noch nicht beobachtet.

Die getrennte vorbereitende Prüfung mit echtem nginx umfasste 16 Datenschutzfälle und eine normale Anfrage, darunter kodierte Pfade, Anmelde-Referrer und interne Fehlerseitenwechsel. Keine dieser Prüfungen garantiert eine Redaktion der nginx-Fehlerlogs oder der Cloudflare-/PM2-Ausgaben. In der Live-Prüfung wurden zwar keine Testwerte in neuen Fehlerlogeinträgen gefunden; fehlerhafte Anfragen oder Upstreamfehler können dort weiterhin vollständige Adressen erzeugen. Bei der Umstellung wurden historische Protokolle nicht gelöscht; der wöchentliche Wartungslauf leert die lokalen Logdateien. Die Datenschutzhinweise behalten diese Einschränkungen ausdrücklich bei.

Die Bestätigung fehlender externer Sicherungen bezieht sich auf den selbst betriebenen Kontodienst, nicht auf die Systeme von GitHub, Cloudflare oder PostHog. Eine erfolgreiche Logrotation sagt nichts über Wiederherstellbarkeit oder Anbieterbackups aus. Die [Datenschutzerklärung](datenschutz.md) beschreibt die belegten Fristen und die unterschiedlichen Protokollarten.

Am 23. Dezember 2026 waren die minimierten nginx-Archive und der aktive Rotationstimer nachweisbar. Der Wartungsworkflow in n8n auf dem zweiten Raspberry Pi wurde am 24. Dezember geprüft. Er startet am Sonntag um 3 Uhr Ortszeit, leert auf dem Kontoserver die Root-PM2-Protokolle und Dateien unter `/var/log` einschließlich nginx und verkürzt das Systemjournal. Die beiden letzten Ausführungen am 13. und 20. Dezember waren erfolgreich. Die Aufbewahrung der Inhalte der geleerten lokalen Protokolldateien beträgt bei regulärem Ablauf höchstens etwa eine Woche. Die genauen Anbieterprotokollfristen, vertraglichen Drittlandgarantien im konkreten Vertragsverhältnis und ein praktisch geprüftes Auskunfts-/Löschverfahren bleiben Aufgaben des Betriebs. IP-Minimierung in Analyseereignissen erstreckt sich nicht auf gesonderte Betriebsprotokolle des Anbieters. Die Beta-Aktivierung erfolgt über die unten beschriebenen Build-Variablen.

## Benötigte Betreiberangaben

| Angabe | Wofür sie benötigt wird |
| --- | --- |
| Vollständiger Name oder Firma/Rechtsform, Vertretung, Anschrift | Verantwortlicher und gegebenenfalls Anbieterkennzeichnung |
| Datenschutzkontakt und Zuständigkeit für Anfragen | Auskunft, Löschung, Beschwerden und Vorfälle |
| Tatsächliche Website-Domain und erfasste App-Fassungen | Geltungsbereich der Hinweise und Tests |
| Zuständige Aufsicht | Informationen über Beschwerdemöglichkeiten |
| Hostinganbieter, Logs, Empfänger und tatsächliche Drittlandzugriffe | Vollständige Beschreibung der Datenflüsse |
| PostHog-Vertragspartner und unterzeichneter AVV | Auftragsverarbeitung |
| Begründete Speicherfristen und umgesetzte Löschverfahren | Hinweise, Löschung und Verarbeitungstätigkeiten |
| Zugriffskreis, Budget und verantwortliche Person für Konfigurationsänderungen | Geschützter und kontrollierter Betrieb |

Keiner dieser Werte darf aus einem Projektnamen, einer Git-Adresse oder dem Rechnerpfad geraten werden.

## PostHog-Projekt vorbereiten

1. Ein Projekt in **PostHog Cloud EU** anlegen. Ein Projekt in der US-Region ist für diese Konfiguration ungeeignet.
2. Im eigenen Konto den Vertrag zur Auftragsverarbeitung erzeugen, die tatsächlichen Vertragsparteien und Anhänge prüfen und unterzeichnen. Nach der aktuell veröffentlichten Anleitung ist der im Konto erzeugte und gegengezeichnete Vertrag maßgeblich; die frei lesbare DPA-Seite allein ersetzt ihn nicht. [PostHog DPA](https://posthog.com/dpa)
3. Die aktuelle [Liste der Unterauftragsverarbeiter](https://posthog.com/sub-processors), Verarbeitungsorte, Supportzugriffe und gegebenenfalls Transfergrundlagen prüfen. EU-Speicherung ist kein Nachweis, dass sämtliche Verarbeitung ausschließlich im EWR stattfindet.
4. Zugriff nur den tatsächlich benötigten Personen erlauben, Konten schützen und öffentliche Dashboards nicht aktivieren. Anbieterzugänge und persönliche API-Schlüssel niemals in die App aufnehmen.
5. Unter **Settings -> Project -> General -> IP data capture** das Speichern von Client-IP-Adressen verwerfen lassen. Organisationsvorgaben allein genügen bei bestehenden Projekten nicht; die konkrete Projekteinstellung prüfen.
6. Die Länderbegrenzung gemäß dem folgenden Abschnitt einrichten und testen.
7. Aufbewahrung, Löschung und Kostenlimit tatsächlich konfigurieren. Die Tarif-Aufbewahrung ist keine automatisch passende Datenschutzfrist. Vorschläge wie 90 Tage sind erst nach verlässlicher technischer Umsetzung als Zusage geeignet.

### Länderzuordnung ohne gespeicherte Stadt und Koordinaten

**Freigabebedingung:** Die App kann nicht aus dem Browser kontrollieren, welche zusätzlichen Eigenschaften PostHog beim Empfang anreichert. Die Betreiberbestätigung `GELUMPE_ANALYTICS_GEOIP_READY=true` darf erst nach Prüfung des realen Projekts gesetzt werden.

Laut [PostHog-Dokumentation](https://posthog.com/docs/privacy/data-collection) entfernt die IP-Verwerfung die IP erst nach den Transformationen. Die Standard-GeoIP-Anreicherung kann davor unter anderem Stadt und Koordinaten an Ereignisse und Personen anhängen. Nur „IP verwerfen“ anzuklicken erfüllt die Länderbegrenzung deshalb nicht.

Vorgehen im Projekt:

1. Unter **Data pipelines -> Transformations** die vorhandene GeoIP-Anreicherung und weitere Ortsanreicherungen prüfen.
2. Die Länderzuordnung vor einer nachfolgenden Minimierung ausführen. Die Transformationen laufen vor der Speicherung in einer konfigurierbaren Reihenfolge. [PostHog-Pipelineoberfläche](https://posthog.com/docs/data-pipelines/surfaces/web-app)
3. Eine passende Transformation einrichten, die von den GeoIP-Eigenschaften ausschließlich den benötigten Ländercode erhält. Andere `$geoip_*`-Angaben entfernen, insbesondere Stadt, Unterregionen, Koordinaten, Postleitzahl und Zeitzone. Auch etwaige verschachtelte Personenfelder, Anfangswerte und zusätzliche Anreicherungen berücksichtigen. Keine nachfolgende Transformation darf diese Werte wieder hinzufügen.
4. Den projektspezifischen Testeingang mit repräsentativen Ereignissen prüfen. Anschließend anhand tatsächlich gespeicherter Testereignisse und gegebenenfalls Personen kontrollieren: Ländercode vorhanden oder unbekannt; keine IP, keine genaueren GeoIP-Felder und keine privaten Nutzdaten. Transformationsvorschau und HTTP-Erfolg allein sind kein Speichernachweis.
5. Die gesonderten Zugriffs-/Sicherheitslogs des Anbieters und ihrer Empfänger hinsichtlich IP-Verarbeitung prüfen. Die Entfernung einer Ereigniseigenschaft ist kein Versprechen, dass der Netzbetreiber niemals eine IP verarbeitet.
6. Konfiguration, Reihenfolge, Prüfdatum und Verantwortlichkeit dokumentieren. Nach Änderungen erneut prüfen.

Wenn sich die Begrenzung im verwendeten Projekt/Tarif nicht verlässlich durchsetzen und prüfen lässt, bleibt die Analyse ausgeschaltet. Alternativ ist ein neu geprüftes Konzept ohne GeoIP mit deaktivierter Ortsanreicherung und entsprechend angepasster Konfiguration und Einwilligung möglich. Nicht nur das Bereitschaftsflag setzen, um die Prüfung zu überspringen.

## Build-Konfiguration

Die Aktivierung verwendet folgende Umgebungsvariablen:

| Variable | Inhalt |
| --- | --- |
| `GELUMPE_ANALYTICS_ENABLED` | Nur nach abgeschlossener Freigabe `true` |
| `GELUMPE_ANALYTICS_PROJECT_KEY` | Öffentlicher PostHog-Projektschlüssel, zum Beispiel `phc_...`; kein persönlicher API-Schlüssel |
| `GELUMPE_ANALYTICS_PRIVACY_URL` | Veröffentlichte, tatsächlich ausgefüllte Datenschutzhinweise unter einer HTTPS-URL |
| `GELUMPE_ANALYTICS_POLICY_VERSION` | Eindeutige Fassung der zugehörigen Einwilligungsinformation |
| `GELUMPE_ANALYTICS_GEOIP_READY` | Nach der oben beschriebenen Betreiberprüfung `true` |

Der Pages-Workflow verwendet die eigene Repository-Variable `GELUMPE_ANALYTICS_WEB_ENABLED`. Nur bei `true` und vollständiger Konfiguration ist die Erfassung auf der Website verfügbar. Der Build prüft die erzeugte Konfiguration und die mitgelieferte Datenschutzerklärung. Die Website verwendet diese Erklärung, wenn keine externe URL gesetzt ist.

Für Desktop- und Android-Beta-Builds gibt es zusätzlich die Repository-Variable
`GELUMPE_ANALYTICS_BETA_ENABLED`. Ist sie `true`, wird die Analysekonfiguration nur für
eine Version im Format `X.Y.Z-beta.N` übernommen. Reguläre Builds bleiben deaktiviert.
Die Workflows übergeben den öffentlichen Projektschlüssel, die Einwilligungsfassung,
die bestätigte Länderbegrenzung und gegebenenfalls eine externe Privacy-URL. Fehlt
die externe URL, öffnet der Consent-Dialog die mitgelieferte Datenschutzerklärung
(DE/EN). Der Build prüft nach dem Erstellen der App die erzeugte Konfiguration und
das Vorhandensein der mitgelieferten Hinweise. Die App prüft neben der Informationsfassung den Umfang der Einwilligung. Die Erweiterung auf Zubehör, Blechy, Fehlercodes und Web-Statistiken verlangt eine neue Zustimmung. Eine gespeicherte Ablehnung gilt weiter. Ein leerer oder deaktivierter Beta-Schalter schaltet die Analyse aus.

`GELUMPE_ANALYTICS_BETA_ENABLED` und `GELUMPE_ANALYTICS_WEB_ENABLED` stehen auf `true`
(in GitHub abgelesen am 2. Januar 2027). Sie gelten ab dem nächsten Build der Beta und der Website.

Der öffentliche Projektschlüssel ist in GitHub als Actions-Variable hinterlegt. Die
Länderbegrenzung wurde am 19. Dezember 2026 mit gespeicherten Testereignissen geprüft.
Bei einer Änderung der PostHog-Transformationen muss diese Prüfung wiederholt werden.

Die Werte werden bei der Erstellung der Website/App übernommen. Ein öffentlicher Erfassungsschlüssel kann von Nutzern eingesehen werden und gewährt nicht die Berechtigungen eines persönlichen Verwaltungs-/Löschschlüssels. Persönliche Schlüssel gehören ausschließlich in eine geschützte Betreiberumgebung.

Die mitgelieferte Datenschutzerklärung umfasst Websitebetrieb, Kontodienst, Profile, externe App-Funktionen und die freiwillige App-Analyse. Sie ist auch bei ausgeschalteter Analyse in den Einstellungen verfügbar. Bei Verwendung einer externen Privacy-URL müssen Zielseite und Fassung zum ausgelieferten Datenfluss passen.

## Einwilligung und Rechte

Der erste Einwilligungsdialog bietet Ablehnen, Einstellungen und Alle akzeptieren als gleichwertige Aktionen an. In den Einstellungen des Dialogs wird der notwendige Speicher als aktiv angezeigt. Optionale Analyse ist vor der Einwilligung ausgeschaltet. Die derzeit nicht verfügbare Spielstatistik bleibt deaktiviert. Alle akzeptieren betrifft die verfügbaren freiwilligen Kategorien.

Die App-Einstellungen müssen die aktuelle Wahl, den erklärten Umfang und den Link zu den veröffentlichten Hinweisen erreichbar machen. Ablehnen darf nicht schwieriger sein als Erlauben. Ein geschlossener Dialog ist keine Zustimmung. Eine neue wesentliche Zweckbeschreibung darf nicht ungefragt eine alte Zustimmung weiterverwenden.

Die zufällige Gastkennung erlaubt Wiedererkennung einer Installation, nicht automatisch einer natürlichen Person. Mehrere Installationen können zur selben Person gehören. Der vorhandene [Discord-Login](konto.md) schaltet keine Analyse ein und führt getrennte Verläufe nicht mit dem Konto zusammen.

Die lokale Speicherung verwendet `cee.analytics.consent` für Auswahl, Informationsfassung, Umfang, Zeitpunkt und gegebenenfalls freiwillige Länderangabe; `cee.analytics.id` enthält die nach Zustimmung erzeugte zufällige Kennung. Bei Widerruf werden die Kennung und die Länderangabe entfernt und laufende Anfragen nach Möglichkeit abgebrochen. Es gibt keine dauerhafte Ereigniswarteschlange und keine automatischen Wiederholungen: Ausfälle oder Offline-Nutzung können daher Messlücken erzeugen. Eine geänderte Informationsfassung verlangt eine erneute Wahl. Die lokale Auswahl und die mit Ereignissen übermittelte Einwilligungsfassung ersetzen keinen vollständig eingerichteten Nachweis- und Rechteprozess.

Eine freiwillige Länderangabe schaltet GeoIP für die betreffenden Ereignisse ab und setzt den angegebenen Ländercode. Die automatisch abgeleitete Netzherkunft und eine manuelle Angabe bleiben über ihre Herkunft unterscheidbar. Eine solche Korrekturmöglichkeit ist keine Erlaubnis, die serverseitige Länderbegrenzung für die automatische Variante zu überspringen.

Widerruf stoppt weitere Erfassung. Schon übermittelte Daten werden dadurch nicht automatisch gelöscht. Für Lösch-/Auskunftsanfragen ist ein Verfahren vorzusehen, das Daten anhand der Analysekennung findet, die Berechtigung angemessen prüft und innerhalb der gesetzlichen Fristen bearbeitet. Browserdaten löschen ist kein serverseitiger Löschauftrag. Anbieterberechtigung und tatsächliche Löschung von Ereignissen, Personen und gegebenenfalls Exporten prüfen, ohne unnötig weitere Identitätsdaten zu verlangen.

Die App zeigt die bestehende Kennung bei aktiver Analyse in den Analyse-Einstellungen an. Ein automatischer serverseitiger Löschendpunkt ist nicht Bestandteil dieser Ausbaustufe. Hinweise und Supportverfahren müssen erklären, wie eine Kennung vor dem Widerruf für eine anschließende Anfrage gesichert werden kann.

### Rechteanfragen bearbeiten

Anfragen kommen über die in der [Datenschutzerklärung](datenschutz.md) angegebene Kontaktadresse. Der Betreiber dokumentiert den Eingang, die Art der Anfrage, die Prüfung der Berechtigung und das Ergebnis. Die Antwort erfolgt grundsätzlich innerhalb eines Monats nach Art. 12 Abs. 3 DSGVO. Eine erforderliche Verlängerung wird innerhalb dieser Frist begründet.

- Bei einer Anfrage zur Analyse fragt der Betreiber nur bei Bedarf nach der in den Einstellungen sichtbaren Analysekennung. Der Zugriff auf Kontodaten und Analyseereignisse wird getrennt geprüft.
- Für Auskunft wird im privaten PostHog-Projekt nach dem exakten Ereignisfeld `distinct_id` gefiltert und das Ergebnis auf Daten Dritter geprüft, bevor es über einen geeigneten Kontaktweg bereitgestellt wird.
- Für Löschung wird die Ereignislöschung anhand derselben Kennung im Projekt ausgelöst und anschließend mit einer erneuten Abfrage kontrolliert. Da keine Personenprofile angelegt werden, ist auch die Ereignislöschung über die [PostHog-Datenlöschung](https://posthog.com/docs/privacy/data-storage) relevant. Sicherungen können bis zu ihrer regulären Ablauffrist bestehen. Die weitere Nutzung kann nach Widerruf mit jeder neuen Einwilligung eine neue Kennung erzeugen.
- Bei Kontodaten steht die Kontolöschung in der App zur Verfügung. Für Rechteanfragen zu gespeicherten Kontodaten prüft der Betreiber die Zuordnung zum Discord-Konto. Die Löschung des GELUMPE-Kontos ist unabhängig von Discord und PostHog.
- Bei einer Anfrage zu Verbindungsprotokollen prüft der Betreiber, ob die Daten zugeordnet werden können und ob ihre weitere Speicherung noch erforderlich ist. Der minimierte nginx-Log enthält keine Nutzerkennung.

Die Anbieterfunktionen für die Löschung anhand einer Analysekennung sind in der Dokumentation beschrieben. Eine echte Ende-zu-Ende-Löschprobe im Projekt ist als Betriebsprüfung durchzuführen.

Ein Verzeichnis der Verarbeitungstätigkeiten, dokumentierte technische und organisatorische Maßnahmen sowie die Prüfung, ob eine Datenschutz-Folgenabschätzung erforderlich ist, gehören zur Betriebsvorbereitung. Eine Folgenabschätzung ist vom konkreten Risiko abhängig und nicht allein wegen dieser Funktionsbezeichnung automatisch erforderlich.

## Ereignisse und erste Auswertungen

| Ereignis | Aussage | Fachliche Eigenschaften |
| --- | --- | --- |
| `page_viewed` | Ein bekannter App-Bereich wurde geöffnet | `page`, `account_state` |
| `account_state_observed` | Der Anmeldestatus wurde nach dem Seitenaufruf festgestellt oder hat sich geändert | `account_state` |
| `account_sign_in` | Eine aktive Anmeldung wurde erfolgreich abgeschlossen | keine zusätzlichen Eigenschaften |
| `$pageview` | Ein Seitenaufruf auf der öffentlichen Website für PostHog Web Analytics | `page`, `$current_url`, `$pathname`, `$host`, `$session_id`, `$lib` |
| `accessory_viewed` | Mindestens die Hälfte einer Produktkarte mit Shop-Link ist sichtbar | `item_id` |
| `accessory_clicked` | Der Shop-Link wurde angeklickt | `item_id` |
| `rescue_choice` | Bei Blechy wurde eine vorgegebene Antwort gewählt | `topic`, `answer` |
| `toast_error` | Eine neue Fehlermeldung wurde eingeblendet | `page`, `topic`, `error_code` |
| `catalog_item_viewed` | Eine öffentliche Katalog-Detailansicht wurde geöffnet | `feature`, `item_id` |
| `transfer_started` | Ein beobachteter Übertragungsversuch beginnt | `feature`, `route`, `attempt_id`, gegebenenfalls `item_id`, `effect_kind`, `slot` |
| `transfer_result` | Ein Ergebnis desselben beobachteten Versuchs liegt vor | dieselbe `attempt_id`, tatsächliche `route`, `outcome`, gegebenenfalls kontrollierter `error_code` |
| `operation_started` | Ein beobachteter Werkzeugvorgang beginnt | `feature`, `step`, `attempt_id`, gegebenenfalls feste `item_id` |
| `operation_result` | Ein fachlicher Prüf-/Verarbeitungsschritt meldet ein Ergebnis | `feature`, `step`, `outcome`, gegebenenfalls `attempt_id`, kontrollierter `error_code` und `count` |

Web Analytics zählt nur die zusätzlichen `$pageview`-Ereignisse auf `https://gelumpe.morgenschiss.de`. Die App setzt den Pfad aus dem bekannten Bereich zusammen. Suchparameter, Fragmente und Verweise bleiben außen vor. Eine zufällige Sitzungskennung gilt im Tab bis zum Neuladen, Widerruf, 30 Minuten ohne Seitenwechsel oder spätestens 24 Stunden. Für die Zahl aktiver Installationen zählt nur `page_viewed`. Eine automatische Wiederherstellung zählt nicht als neue Anmeldung. Eine Installation erscheint pro Kalendertag in der höchsten beobachteten Gruppe: angemeldet, abgemeldet, unbekannt. Frühere Ereignisse ohne Status und nicht auflösbare Sitzungen bleiben unbekannt. Die Erweiterung auf den Anmeldestatus erfordert eine neue Zustimmung.

Zubehöransichten zählen beim Erreichen der Sichtbarkeitsschwelle. Ein erneutes Einblenden kann eine weitere Ansicht ergeben. Klicks belegen keinen Kauf. Blechys Suchtext und die Inhalte abgelegter Dateien bleiben lokal. Fehlercodes sind feste Schlüssel aus der Texttabelle. Für freie Meldungen steht `unclassified`. Wiederholt sich eine noch sichtbare Meldung, zählt die App sie einmal.

`route` unterscheidet `usb`, `sd`, `emulator`, `file_picker` und `download`. Ein Sample auf der virtuellen Karte zählt als `emulator`. `outcome` unterscheidet `initiated`, `success`, `cancelled`, `error` und `unavailable`. Eine fehlende Ergebnisnachricht ist unbekannt, keine bestätigte Ablehnung oder Störung. Nach einem Zustimmungswechsel wird ein alter Versuch nicht unter einer neuen Analysekennung fortgesetzt.

Die Werkzeugereignisse verwenden folgende Schritte:

| Werkzeug | Schritt | Zusätzliche Merkmale |
| --- | --- | --- |
| Sample Generator | `generate`, `download` | Bei einem Auftrag feste Soundart oder `custom`, Anzahl erzeugter Varianten, beim Modell-Download feste Modellkennung |
| Stem Extractor | `split`, `download` | Feste Modellkennung |
| Sample Editor | `open` | Ergebnis nach Einlesen und Analyse, auf der Seite Editor und im Fenster eines Samples |
| Kataloge (`sample_set`) | `create` | Zahl angelegter Kataloge im Feld `count`, `cancelled`, wenn keiner entstand |
| USB-Ton | `listen`, `record` | Bei Aufnahme Zahl der Audioaussetzer im Feld `count`, Verbindungsverlust als Fehler |
| Backups | `create` | Erstellung des Archivs, eigener Transferversuch der Sicherung beim Speichern |
| Emulator | `start` | `e2` oder `esx`, Erfolg nach bestätigtem Boot |
| Firmware Patcher (`firmware`) | `patch`, `check` | Nur `operation_result`, ohne `attempt_id` |
| Plugins | `probe`, `compile`, `export`, `transfer` | Nur `operation_result`, ohne `attempt_id`. `probe` meldet Erfolg und Fehler, `compile` und `export` nur Fehler, `transfer` nur `unavailable`, wenn kein Ziel da ist |

Technische Vergleichsmerkmale sind `app_version`, `platform`, `client`, `language`, `connection`, `schema_version` und `consent_version`, gegebenenfalls `model` und `firmware_version`. `country_source` unterscheidet freiwillige Angabe und IP-Zuordnung; der verbleibende PostHog-Ländercode ist `$geoip_country_code`. Die zufällige `distinct_id` bezeichnet eine teilnehmende Installation, keine verifiziert einzelne Person. Personenprofile werden mit dieser Integration nicht angelegt.

Das private Dashboard wertet die letzten 30 Tage aus. Die vier Balkendiagramme zeigen Aufrufe je Bereich, sichtbare Zubehörprodukte und Shop-Klicks, die erste Themenwahl bei Blechy sowie Fehler nach Bereich und Code. Der Platzhalter `{filters}` in den SQL-Abfragen übernimmt die Dashboard-Filter. Die Zahl der Kennungen gibt an, wie viele Installationen beteiligt waren.

Weitere Auswertungen:

- **Plugin-Ablauf:** Detailansicht → Übertragungsversuch → beobachtetes Ergebnis, nach öffentlicher `item_id` und tatsächlichem Weg. Dateidownloads und bestätigte Schreibwege getrennt darstellen.
- **Übertragungsqualität:** verschiedene Versuche anhand `attempt_id` zählen; Erfolg, Abbruch, Fehler, nicht verfügbare und fehlende Ergebnisse je Weg unterscheiden. Für echtes USB zusätzlich `connection=real_device` filtern.
- **Probleme nach Version:** Ergebnisquoten fachlicher Schritte nach App-Version, Plattform und bekanntem Modell vergleichen; Rohfehlerzahlen immer mit der Zahl beobachteter Vorgänge anzeigen.

Für spätere Länder- und Zeitvergleiche stets die Gruppengröße anzeigen. Physische Pad-, Sample- oder MFX-Spieltrends lassen sich aus diesen App-Ereignissen noch nicht ableiten.

## Fachliche Grenzen der Diagramme

Wenn Schreiben und Entfernen im lokalen Speicher vollständig blockiert sind, kann die App die neue Wahl nur für die aktuelle Sitzung beachten. Sie zeigt dann eine Warnung statt einer Speicherbestätigung. Solange dieser Zustand besteht, stellt sie keine alte Zustimmung wieder her. Für einen dauerhaften Widerruf sind die lokalen Website-/App-Daten über Browser- oder Systemeinstellungen zu entfernen; die App kann einen vollständig schreibgeschützten alten Datensatz nicht selbst löschen.

- USB-Protokollaufrufe können auch gegen den Emulator laufen. Die Eigenschaft `connection` unterscheidet `real_device`, `emulator` und `none`; für Aussagen über echte Geräteübertragungen nach `real_device` filtern. USB-Transfers behalten die beim Start beobachtete Umgebung auch bei einem späteren Verbindungswechsel.
- Öffentliche Effekte und Modulationen tragen feste Katalogkennungen. Bearbeitete eigene Kopien werden als `custom` erfasst. Effektart und numerischer Preset-Slot beschreiben eine App-Bearbeitung beziehungsweise Übertragung, keine hörbare Nutzung des Effekts.
- Ansichten sind Interesse; Download-Auslösung ist Absicht; eine Schreibbestätigung ist ein technisches Ergebnis. Keines davon darf als tatsächliche Gerätenutzung ausgegeben werden.
- Vergleiche benötigen passende Nenner, beispielsweise aktive teilnehmende Installationen, kompatible Gerätesitzungen oder beobachtete Zeit. Unbekannte Werte und fehlende Messfähigkeit dürfen nicht als Null-Nutzung zählen.
- Länderwerte beschreiben grobe Netzherkunft. VPN, Reisen, wechselnde IP-Adressen und freiwillige Korrekturen können die Zuordnung beeinflussen.
- Zustimmende App-Nutzer sind eine Stichprobe. Kleine Gruppen, unterschiedliche Teilnahmequoten, Vielnutzer und Versionswechsel können Ranglisten verzerren.
- Ein Anstieg nach einer Veröffentlichung zeigt einen zeitlichen Zusammenhang, keinen automatisch bewiesenen Einfluss eines Künstlers.

## Prüfung vor Aktivierung

- [ ] Verantwortlicher, Anschrift, Kontakt und zutreffende Anbieterangaben sind vollständig.
- [ ] Datenschutzhinweise sind ausgefüllt, veröffentlicht, erreichbar und mit der tatsächlichen Netzwerkinventur abgeglichen.
- [ ] PostHog-EU-Projekt, gegengezeichneter AVV, Empfänger und etwaige Drittlandübermittlungen sind geprüft.
- [ ] Projekt verwirft IP-Adressen; Länderbegrenzung und Transformationsreihenfolge sind an gespeicherten Testdaten nachgewiesen.
- [ ] Speicherfristen, Löschprozesse, Zugriffe, Kostengrenzen und die Bearbeitung von Rechteanfragen sind festgelegt und getestet.
- [ ] Ohne vollständige Konfiguration, ohne Wahl, nach Ablehnung und nach Widerruf entstehen keine neuen Analyseanfragen.
- [ ] Nach Zustimmung gelangen nur die erlaubten Ereignisse und Eigenschaften in das EU-Testprojekt; keine Pfade, Namen, Freitexte oder Inhalte.
- [ ] Abbruch, Fehler, Download-Auslösung sowie bestätigte USB-/SD-Ergebnisse sind richtig unterschieden.
- [ ] Website, Desktop und gegebenenfalls Mobil-App wurden in ihren tatsächlich ausgelieferten Fassungen geprüft.
- [ ] `npm test`, `npm run test:e2e` und der Dokumentationstest sind erfolgreich; eine neue Versions-/Zweckbeschreibung ist dem Einwilligungsstand zugeordnet.

Die Integration und lokale Tests ersetzen weder die Betreiberangaben noch die Prüfung des realen PostHog-Projekts. Diese Checkliste ist eine Freigabevorbereitung und kein Nachweis, dass die offenen Punkte bereits erledigt sind.

## Quellen

Abgeglichen am 19. Dezember 2026:

- [§ 25 TDDDG](https://www.gesetze-im-internet.de/ttdsg/__25.html), [§ 5 DDG](https://www.gesetze-im-internet.de/ddg/__5.html) und [DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679).
- [DSK: Orientierungshilfe Digitale Dienste](https://www.datenschutzkonferenz-online.de/media/oh/OH_Digitale_Dienste.pdf).
- [PostHog: Capture API](https://posthog.com/docs/api/capture-v1), [Datenerfassung](https://posthog.com/docs/privacy/data-collection) und [Datenspeicherung](https://posthog.com/docs/privacy/data-storage).
- [PostHog: Transformationen](https://posthog.com/docs/data-pipelines/transformations) und [Pipelineoberfläche](https://posthog.com/docs/data-pipelines/surfaces/web-app).
- [PostHog: DPA](https://posthog.com/dpa), [Unterauftragsverarbeiter](https://posthog.com/subprocessors) und [Preise](https://posthog.com/pricing).
