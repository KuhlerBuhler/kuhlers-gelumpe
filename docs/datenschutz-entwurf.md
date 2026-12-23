# Datenschutzhinweise für GELUMPE: Entwurf

Stand: 19. Dezember 2026. **Nicht zur unveränderten Veröffentlichung bestimmt.** Alle Angaben in eckigen Klammern müssen vor Veröffentlichung ersetzt, die gewählten Rechtsgrundlagen und die tatsächlichen Dienste geprüft werden. Die Betriebsprüfung steht in [analytics.md](analytics.md), die Angaben zur Anbieterkennzeichnung in [impressum-entwurf.md](impressum-entwurf.md).

## 1. Verantwortlicher und Kontakt

Verantwortlich für das hier beschriebene Angebot ist:

```text
Pascal Fritzsche
Hainichener Straße 6
09569 Oederan, Deutschland
Datenschutzkontakt: pascal.fritzsche@morgenschiss.de
```

Diese Hinweise gelten für https://gelumpe.morgenschiss.de und die Desktop-/Mobilfassungen [ERFASSTE APP-FASSUNGEN]. Für die Downloadplattformen und externe Angebote gelten ergänzend deren eigene Hinweise.

## 2. Verwendung eigener Dateien und des Geräts

GELUMPE verarbeitet die von Ihnen ausgewählten Firmware-, Pattern-, Sample-, Effekt- und Plugin-Dateien sowie bei einer Verbindung die für die gewählte Funktion benötigten Gerätedaten. Die Bearbeitung erfolgt in der App beziehungsweise dem Browser und gegebenenfalls im lokal gestarteten Emulator. Wenn Sie eine Übertragung anfordern, werden die betreffenden Daten an das angeschlossene Gerät oder den gewählten Speicherort geschrieben.

Die optionale Nutzungsanalyse erhält keine Firmware-, Sample- oder Pattern-Inhalte, keinen Plugin-Quelltext, keine privaten Datei- und Ordnernamen und keine vollständigen lokalen Pfade. Aus der lokalen Verarbeitung folgt nicht, dass die App insgesamt keine Internetverbindungen aufbaut. Downloads, Aktualisierungen und einzelne externe Funktionen werden in Abschnitt 4 gesondert behandelt.

Rechtsgrundlage für die Bereitstellung der angeforderten Funktionen: [TATSÄCHLICH PASSENDE RECHTSGRUNDLAGE UND ZWECK FESTLEGEN]. Lokale Dateien verbleiben an den von Ihnen gewählten Speicherorten. Für selbst gespeicherte Dateien und Sicherungen bestimmen Sie die Aufbewahrung.

## 3. Websitebetrieb und technisch notwendige Speicherung

### Statische Website über GitHub Pages

Die Website `gelumpe.morgenschiss.de` wird über GitHub Pages ausgeliefert. Anbieter ist GitHub; dessen Datenschutzhinweise nennen GitHub Inc., 88 Colin P. Kelly Jr. St., San Francisco, CA 94107, USA, und GitHub B.V., Prins Bernhardplein 200, 1097 JB Amsterdam, Niederlande. Beim Abruf erhält GitHub die für die Auslieferung und Sicherheit erforderlichen Verbindungsdaten, unter anderem IP-Adresse und angeforderte Ressource. Diese Verarbeitung ist unabhängig von Ihrer Entscheidung zur optionalen PostHog-Analyse. Weitere Angaben stehen in der [Datenschutzerklärung von GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

[WEBSITEBETRIEB: VERTRAGLICH ZUSTÄNDIGE GITHUB-GESELLSCHAFT, VERARBEITUNGSORTE, KONKRETE PROTOKOLLFRISTEN UND ÜBERMITTLUNGSGARANTIEN VOR VERÖFFENTLICHUNG PRÜFEN.] Als Rechtsgrundlage für Bereitstellung und Missbrauchsschutz ist Art. 6 Abs. 1 lit. f DSGVO vorgesehen; das berechtigte Interesse besteht im sicheren und zuverlässigen Betrieb der Website. [DIESE EINORDNUNG ANHAND DES TATSÄCHLICHEN ANGEBOTS ABSCHLIESSEND PRÜFEN.]

### Kontodienst und Verbindungsprotokolle

Der Kontodienst unter `morgenschiss.de/api/blechtribe` wird auf einem eigenen Server im Privathaushalt des oben genannten Betreibers in Oederan, Deutschland, ausgeführt. Die Verbindung läuft über Cloudflare und den Webserver nginx. Cloudflare Inc., 101 Townsend St., San Francisco, CA 94107, USA, verarbeitet dabei Netzwerk- und HTTP-Verbindungsdaten zur Weiterleitung und zum Schutz des Dienstes. [CLOUDFLARES TATSÄCHLICHE VERTRAGS-/ÜBERMITTLUNGSGRUNDLAGEN VOR VERÖFFENTLICHUNG PRÜFEN.] Einzelheiten des Anbieters stehen in der [Datenschutzerklärung von Cloudflare](https://www.cloudflare.com/privacypolicy/).

nginx führt getrennte Zugriffs- und Fehlerprotokolle. Für Kontoanfragen wird ein minimierter Zugriffslog verwendet. Dieser enthält ausschließlich Zeitpunkt, eine fest vorgegebene Routenklasse, HTTP-Status und Bearbeitungsdauer. URL-Parameter, individuelle Pfadzusätze, IP-Adresse, Referrer, Browserkennung, Cookies, Autorisierungsheader und Anfrageinhalte werden in diesem Zugriffslog nicht gespeichert. Unbekannte Routen werden einer festen Sammelkategorie zugeordnet. Die betroffenen Anfragen werden nicht zusätzlich im normalen Zugriffslog gespeichert.

Die Erkennung berücksichtigt auch Anmeldeadressen im Referrer und vorsorglich Prozentkodierungen. Deshalb können weitere entsprechend gekennzeichnete Anfragen ebenfalls im minimierten Log erscheinen. Für andere Anfragen enthält der normale Zugriffslog weiterhin Gegenstellenadresse des Webservers, gegebenenfalls HTTP-Benutzernamen, Zeitpunkt, Anfrage einschließlich URL-Parametern, HTTP-Status, Antwortgröße, Referrer und Browserkennung. Bei einem vorgeschalteten Proxy ist die Gegenstellenadresse nicht zwingend Ihre ursprüngliche IP-Adresse.

Die Minimierung betrifft Zugriffsprotokolle. In nginx-Fehlerprotokollen können insbesondere bei fehlerhaften Anfragen oder Fehlern des dahinterliegenden Dienstes weiterhin vollständige Anfrageadressen und weitere technische Verbindungsdaten enthalten sein. Vor der Umstellung angelegte Zugriffsprotokolle und Archive wurden durch die Umstellung nicht verändert oder gelöscht. Die Protokolle dienen der Fehleranalyse und dem Schutz des Dienstes. Sie sind von den minimierten PostHog-Analyseereignissen getrennt. Das Löschen Ihrer Analysekennung entfernt diese Protokolle nicht.

Die nginx-Protokolle werden täglich rotiert; 14 Archivstände werden neben der laufenden Datei aufbewahrt. Dies ist eine Anzahl von Rotationen, keine zugesicherte Löschung nach exakt 14 Kalendertagen. Die neue minimierte Logdatei wird von derselben Rotationsregel erfasst. Zugriff auf die lokalen Protokolle haben die entsprechend berechtigten Serveradministratoren. [FEHLERPROTOKOLLE UND ALTE ARCHIVE: ERFORDERLICHE INHALTE, ZUGRIFFE, FRISTEN UND LÖSCHVERFAHREN VOR VERÖFFENTLICHUNG ABSCHLIESSEND PRÜFEN.]

Zusätzlich schreibt der Prozessmanager PM2 Betriebs- und Fehlerausgaben von Kontodienst, Datenbank und Cloudflare-Verbindung in lokale Dateien. Dafür wurde bei der Prüfung keine feste Rotation oder Löschfrist nachgewiesen. Diese Ausgaben sind kein automatischer Mitschnitt sämtlicher HTTP-Anfragen; ihre Inhalte hängen vom jeweiligen Dienst ab. [PM2- UND ANBIETERPROTOKOLLE: ERFORDERLICHE FELDER, ZUGRIFF, RECHTSGRUNDLAGE UND TECHNISCH DURCHGESETZTE LÖSCHFRISTEN VOR VERÖFFENTLICHUNG FESTLEGEN. EINE FRIST DARF NICHT AUS DER NGINX-ROTATION ABGELEITET WERDEN.]

Die App speichert lokale Einstellungen wie Sprache und Darstellung. Außerdem merkt sie sich Ihre Analyseentscheidung und deren Fassung, damit Ihre Wahl berücksichtigt werden kann. Für unbedingt erforderliche Speicherung beziehungsweise Zugriffe gilt die Ausnahme des § 25 Abs. 2 Nr. 2 TDDDG; eine gegebenenfalls anschließende Verarbeitung personenbezogener Daten braucht zusätzlich eine passende DSGVO-Rechtsgrundlage. [TATSÄCHLICHE SPEICHER UND ZWECKE VOR VERÖFFENTLICHUNG ABGLEICHEN.]

Das Löschen des Browser- oder App-Speichers entfernt die dort gespeicherten Einstellungen und Analysekennungen. Es ist keine automatische Löschung bereits beim Analysedienst vorhandener Daten.

## 4. Internetfunktionen außerhalb der Nutzungsanalyse

Für die jeweils gewählte Funktion können Verbindungen zum Websitehost, zu Download- und Release-Anbietern oder anderen Diensten erforderlich sein. Hierbei erhält die jeweilige Gegenstelle zumindest die für die Verbindung erforderlichen Netzwerkdaten. Eine Ablehnung der Nutzungsanalyse schaltet diese eigenständigen Funktionen nicht pauschal ab.

Vor Veröffentlichung ist diese Tabelle anhand der ausgelieferten Fassung und eines Netzwerkmitschnitts zu vervollständigen. Nicht verwendete Einträge sind zu entfernen:

| Funktion | Tatsächlicher Dienst und Auslöser | Zu ergänzende Angaben |
| --- | --- | --- |
| Website und App-Ressourcen | GitHub Pages; bei Aufruf der Website | Auslieferung, Empfänger und offene Anbieterfristen siehe Abschnitt 3 |
| Kontodienst | Betreiber-Server hinter Cloudflare und nginx; bei Kontofunktionen | Verbindung und Protokolle siehe Abschnitt 3; Kontospeicherung siehe unten |
| App-/Firmwarehinweise, Downloads und Prüfnachweise | Release- und Quelldateien, unter anderem über GitHub; je nach Fassung automatisch oder bei Auswahl | Genaue Hosts, Auslöser, Betreiber, Rechtsgrundlage, Übermittlungsgrundlage |
| Original-Firmware und gegebenenfalls Hacktribe-Ressourcen | Korg beziehungsweise Quell-/Downloadanbieter; bei entsprechender Auswahl | Direkter Abruf oder Link, Empfänger und Bedingungen |
| Discord-Seite in der App | Die vorhandene Serveransicht ruft die Discord-Widget-API beim Öffnen ab | Empfänger, konkret übermittelte Daten, Aktualisierungsverhalten und Rechtsgrundlage prüfen |
| Externe Links, etwa Projektseiten oder Spendenangebote | Beim Öffnen des Links die jeweilige Zielseite | Ziele und Verantwortlichkeiten zutreffend benennen |

### Anmeldung mit Discord

Soweit die Kontofunktion in Ihrer App-Fassung aktiviert ist, können Sie sich mit Ihrem eigenen Discord-Konto anmelden. Der Kontodienst auf `morgenschiss.de` verarbeitet die Discord-Kennung, den Anzeigenamen, das Profilbild und die zur Berechtigungsprüfung benötigten Mitgliedschafts- und Rollenangaben. Die Discord-Freigabe umfasst Identität, Mitgliedschaft und Beitritt zum BLECHTRIBE-Discord. Discord ist dabei ein eigener Empfänger; es gelten ergänzend die [Datenschutzhinweise von Discord](https://discord.com/privacy).

Die Anmeldung bleibt höchstens 30 Tage gültig. Auf der Website wird dazu ein technisch notwendiges Sitzungscookie des API-Servers verwendet; die Desktop- und Android-App verwenden den Betriebssystem-Tresor. Beim Abmelden wird die Sitzung widerrufen. Über die Kontofunktion können Sie die gespeicherten Kontodaten und alle Sitzungen löschen. Ihre lokalen Dateien bleiben erhalten. Die Anmeldung schaltet keine Analyse ein und verknüpft Ihre Discord-Kennung nicht mit der zufälligen Analysekennung.

### Kontodaten und Sicherungen

Das Profil mit Discord-Kennung, Anzeigename und öffentlicher Profilbildadresse sowie die zur Anmeldung benötigten Sitzungsangaben werden in der lokalen STDB-Datenbank des Kontodienstes gespeichert. Sitzungstoken werden serverseitig nur als Hash gespeichert; Discord-Access-Token und Client-Secret werden nicht als Kontodatensätze gespeichert. Das Profil bleibt bis zur Kontolöschung erhalten; eine automatische Löschung inaktiver Profile ist derzeit nicht eingerichtet.

Sitzungen werden spätestens 30 Tage nach Anmeldung ungültig. Abgelaufene Datensätze werden beim Zugriff entfernt und bei neuen Anmeldungen höchstens stündlich gesammelt bereinigt. Die Gültigkeitsfrist ist daher keine Garantie, dass jeder unbenutzte abgelaufene Datensatz sofort physisch gelöscht wird. Offene Anmeldevorgänge und kurzfristige Übergaben sind höchstens fünf Minuten gültig und liegen im Prozessspeicher. Die technische Beschreibung steht in [konto.md](konto.md).

Wenn Sie „Mein Profil“ speichern, verarbeitet der Kontodienst zusätzlich Ihre Kurzbeschreibung,
bis zu drei Links, die eingestellte Sichtbarkeit und eine zufällige Profilkennung. Jeder mit dem
Profil-Link kann Ihren Discord-Anzeigenamen sehen. Bei öffentlicher Sichtbarkeit sind auch die
Kurzbeschreibung und die Links abrufbar. Besucher brauchen dafür kein Konto. Sie können die
Sichtbarkeit jederzeit in „Mein Profil“ ändern. Die Kontolöschung entfernt auch dieses Profil.

Für die neuen Kontodaten konnte bei der Prüfung keine laufende automatische Sicherung oder Wiederherstellungsprüfung nachgewiesen werden. Ein vorhandener alter STDB-Sicherungsordner enthielt keine Sicherung dieser Kontotabellen. Für diesen selbst betriebenen Kontodienst bestehen nach Bestätigung des Betreibers keine externen Sicherungen. Diese Aussage betrifft nicht die eigenständigen Systeme von GitHub, Cloudflare oder PostHog. [SICHERUNGSKONZEPT, WIEDERHERSTELLBARKEIT UND DEN UMGANG MIT GELÖSCHTEN KONTEN BEI EINER KÜNFTIGEN WIEDERHERSTELLUNG VOR VERÖFFENTLICHUNG FESTLEGEN.]

Für die Kontofunktionen sind die tatsächlichen Rechtsgrundlagen und die Discord-Übermittlungen einschließlich Garantien noch abschließend festzulegen. [KONTODIENST: RECHTSGRUNDLAGEN, EMPFÄNGER UND ANBIETERFRISTEN VOR VERÖFFENTLICHUNG PRÜFEN.]

## 5. Freiwillige App-Analyse mit PostHog

Wir möchten verstehen, welche App-Funktionen verwendet werden, an welchen Schritten Schwierigkeiten auftreten und welche Übertragungswege hilfreich sind. Dazu verwenden wir nach Ihrer Zustimmung PostHog Cloud EU. Empfänger und Auftragsverarbeiter ist PostHog Inc., 2261 Market St., #4008, San Francisco, CA 94114, USA.

Vor Ihrer Zustimmung und bei Ablehnung sendet die eingebaute Analyse keine Ereignisse an PostHog. Die App bleibt ohne Analyse nutzbar. Es werden für diese Analyse keine Sitzungsaufzeichnungen, Bildschirmaufnahmen, automatischen Klickaufzeichnungen oder Werbeprofile eingesetzt. Auch Heatmaps, automatische Web-Vitals-Erfassung, externe KI-Auswertung und das interne KI-Training von PostHog sind für dieses Projekt ausgeschaltet. Es werden keine PostHog-Personenprofile angelegt.

### Welche Angaben wir auswerten

- Geöffnete App-Bereiche und Detailansichten öffentlicher Katalogeinträge, beispielsweise eines Plugins oder Effekts.
- Angeforderte Übertragungen und ihre technisch beobachtbaren Ergebnisse, unterschieden nach USB, direkter SD-Karte, Dateiauswahl und Download.
- Vordefinierte Funktions-, Schritt- und Fehlerkategorien; keine ungefilterten Fehlermeldungen oder Freitexte.
- Die für den Vergleich benötigten groben technischen Angaben, beispielsweise App-Fassung, Betriebssystem-/Ausführungsplattform, Web-/Desktop-/Mobilfassung, Sprache, Einwilligungs- und Schemafassung, Verbindungsart sowie soweit bekannt Gerätemodell und Firmwareversion.
- Eine zufällige Analysekennung und Ereigniszeitpunkte, um zusammengehörige Vorgänge und wiederkehrende Nutzung zu erkennen. Die Kennung bezeichnet eine Browser- beziehungsweise App-Installation und keine verifiziert einzelne Person. Sie kann auch ohne Benutzerkonto genutzt werden. Sie ist eine pseudonyme Kennung, keine zugesicherte Anonymisierung.
- Nach der unten beschriebenen Einschränkung ausschließlich das ungefähre Land der Internetverbindung. Das ist weder eine Nationalitätsangabe noch eine verlässliche Wohnsitzbestimmung.

Das Auslösen eines Browserdownloads belegt nicht, dass die Datei fertig gespeichert wurde. Eine erfolgreiche Übertragung belegt nicht, dass ein Plugin anschließend auf dem Gerät verwendet wurde. Die Diagramme beziehen sich auf die zustimmenden Nutzer und die tatsächlich beobachtbaren Schritte.

### Land und IP-Adresse

Bei der Verbindung zu PostHog wird Ihre IP-Adresse technisch verarbeitet. Die Projektkonfiguration verwirft die IP-Adresse für die gespeicherten Analyseereignisse. Eine davor ausgeführte Länderzuordnung wird so begrenzt, dass nur das Land erhalten bleibt. Stadt, Koordinaten, Postleitzahl und vergleichbare genauere Ortsangaben werden nicht in den Auswertungsdaten gespeichert. Diese Einschränkung betrifft die gespeicherten Analyseereignisse. Davon getrennte technische Betriebs- und Sicherheitsprotokolle des Anbieters können Netzwerkdaten enthalten. [ANBIETERPROTOKOLLE: UMFANG, ZWECK, ZUGRIFFE UND LÖSCHFRISTEN VOR VERÖFFENTLICHUNG KLÄREN.]

Bei aktiver Analyse können Sie die automatische Länderzuordnung in den Analyse-Einstellungen durch eine freiwillige Länderangabe ersetzen. Für diese Ereignisse wird die automatische GeoIP-Anreicherung abgeschaltet und die gewählte Länderangabe verwendet. Die Auswahl wird lokal mit Ihrer Analyseentscheidung gespeichert und beim Widerruf entfernt.

### Rechtsgrundlage, lokaler Speicher und Empfänger

Grundlage der optionalen App-Analyse ist Ihre Einwilligung nach Art. 6 Abs. 1 lit. a DSGVO und, soweit das Speichern oder Auslesen von Informationen auf Ihrem Endgerät betroffen ist, § 25 Abs. 1 TDDDG. Die Analysekennung wird erst nach Zustimmung erzeugt und unter `cee.analytics.id` im lokalen App-/Browserspeicher gespeichert. Unter `cee.analytics.consent` liegen Ihre Auswahl, deren Fassung und Zeitpunkt sowie gegebenenfalls Ihre freiwillige Länderangabe. Die Kennung bleibt für die Wiedererkennung erhalten, bis sie beispielsweise durch Widerruf oder das Löschen des lokalen Speichers entfernt wird. Die zugehörigen Ereignisdaten unterliegen unabhängig davon der unten beschriebenen Aufbewahrungsfrist.

Wir haben mit PostHog Inc. einen Vertrag zur Auftragsverarbeitung geschlossen. Zugriff auf die Auswertungen hat ausschließlich der oben genannte Betreiber. Das Dashboard ist nicht öffentlich freigegeben. Erforderliche Verarbeitungen durch PostHog und dessen Unterauftragsverarbeiter richten sich nach dem Vertrag.

Die Ereignisdaten werden in PostHog Cloud EU gespeichert. EU-Hosting schließt Zugriffe oder weitere Verarbeitungen außerhalb des Europäischen Wirtschaftsraums nicht aus. Der abgeschlossene Vertrag sieht auch Verarbeitung in den USA und weiteren Ländern der [aktuellen Unterauftragsverarbeiterliste](https://posthog.com/subprocessors) vor. Er enthält Regelungen zum EU-US Data Privacy Framework und zu EU-Standardvertragsklauseln. Informationen zu den Garantien erhalten Sie über den Datenschutzkontakt. [VOR VERÖFFENTLICHUNG DIE FÜR DIE TATSÄCHLICHEN EMPFÄNGER GELTENDEN TRANSFERGRUNDLAGEN UND VERARBEITUNGSORTE ABSCHLIESSEND PRÜFEN.]

### Aufbewahrung und Widerruf

Falls die Auswahl nicht dauerhaft gespeichert werden kann, weist die App darauf hin und beachtet die neue Wahl für die laufende Sitzung. Blockiert Ihr Browser zugleich das Schreiben und Entfernen vorhandener Einstellungen, entfernen Sie für einen dauerhaften Widerruf die lokalen Website-/App-Daten über die Browser- oder Systemeinstellungen. Die App kann vollständig schreibgeschützte alte Einstellungen nicht selbst löschen.

Die Ereignisaufbewahrung im Projekt ist auf ein Jahr eingestellt. Damit vergleichen wir die Nutzung von App-Funktionen, Katalogeinträgen und Übertragungswegen über längere Zeiträume und Jahreszeiten. PostHog löscht ältere Ereignisse monatlich in ganzen Monatsabschnitten; dadurch können einzelne Ereignisse bis ungefähr einen Monat länger erhalten bleiben. Diese Frist gilt unabhängig davon, ob Ihre lokale Analysekennung zuvor entfernt wurde. Eine getrennte Langzeitablage von Analyseexporten ist derzeit nicht eingerichtet. [LÖSCHFRISTEN FÜR ANBIETERBACKUPS UND BETRIEBSPROTOKOLLE SOWIE DEN ABLAUF INDIVIDUELLER LÖSCHANFRAGEN VOR VERÖFFENTLICHUNG KLÄREN.]

Sie können Ihre Zustimmung jederzeit in den App-Einstellungen im Bereich Datenschutz und Analyse widerrufen. Der Widerruf beendet die weitere Analyseerfassung und entfernt die lokale Analysekennung sowie Ihre Länderangabe. Laufende Analyseanfragen werden nach Möglichkeit abgebrochen; eine bereits beim Empfänger eingegangene Anfrage kann dadurch nicht zurückgeholt werden. Es gibt keine dauerhafte Warteschlange und keine automatische Wiederholung fehlgeschlagener oder offline nicht übermittelter Ereignisse. Die Rechtmäßigkeit der vorherigen Verarbeitung bleibt unberührt.

Der Widerruf ist kein automatischer Löschauftrag für bereits übermittelte Daten. Für Auskunft oder Löschung wenden Sie sich an pascal.fritzsche@morgenschiss.de. Damit wir Daten einer zufälligen Kennung finden können, benötigen wir gegebenenfalls die zugehörige Analysekennung. Diese wird bei aktiver Analyse in den Analyse-Einstellungen angezeigt. Sichern Sie sie gegebenenfalls vor dem Widerruf oder dem Löschen des lokalen Speichers, wenn Sie anschließend eine Anfrage zu den bisherigen Daten stellen möchten. Wir erheben nicht vorsorglich weitere Identitätsdaten allein für solche Anfragen.

## 6. Spiel- und Gerätestatistik

Für die Einordnung von App-Aktionen können das grobe Gerätemodell, die Firmwareversion, die Unterscheidung zwischen verbundenem Gerät und Emulator sowie Effektart und numerischer Preset-Slot verarbeitet werden. Diese Merkmale enthalten keine Geräte-Seriennummer und keine individuellen Klangnamen.

Die hier beschriebene Ausbaustufe übermittelt keine Spielstatistik über angeschlagene Pads, gespielte Samples, Notenfolgen oder die tatsächliche MFX-Nutzung am Gerät. App-Aktionen an Effekten oder Plugins sind davon zu unterscheiden.

Eine spätere Spielstatistik über eine verbundene App erhält einen eigenen beschriebenen Zweck und eine unabhängig wählbare Einwilligung. Eine Zustimmung zur heutigen App-Analyse ist keine pauschale Zustimmung zu später hinzukommender Gerätebeobachtung. Vor ihrer Einführung werden diese Hinweise und die Einwilligungsoberfläche entsprechend ergänzt.

## 7. Ihre Rechte

Unter den gesetzlichen Voraussetzungen haben Sie das Recht auf Auskunft, Berichtigung, Löschung, Einschränkung der Verarbeitung und Datenübertragbarkeit. Soweit eine Verarbeitung auf berechtigte Interessen gestützt wird, können Sie aus Gründen Ihrer besonderen Situation widersprechen. Eine Einwilligung können Sie jederzeit mit Wirkung für die Zukunft widerrufen.

Sie können sich bei einer Datenschutzaufsichtsbehörde beschweren, insbesondere in dem Mitgliedstaat Ihres Aufenthaltsorts, Ihres Arbeitsplatzes oder des Orts eines vermuteten Verstoßes. Für uns zuständige Aufsicht: [Sächsische Datenschutz- und Transparenzbeauftragte](https://www.datenschutz.sachsen.de/). Für Rechteanfragen nutzen Sie pascal.fritzsche@morgenschiss.de.

Es findet im Rahmen der beschriebenen Analyse keine automatisierte Entscheidung mit rechtlicher oder vergleichbar erheblicher Wirkung nach Art. 22 DSGVO statt. [VOR VERÖFFENTLICHUNG MIT DEM TATSÄCHLICHEN EINSATZ ABGLEICHEN.]

## 8. Änderungen

Bei neuen Zwecken oder wesentlich geänderter Verarbeitung aktualisieren wir diese Hinweise. Soweit dafür eine neue Einwilligung erforderlich ist, fragen wir sie vor Beginn der betreffenden Analyse ab. Die veröffentlichte Fassung trägt eine eindeutige Versions- und Datumsangabe.

## Quellen für die Fertigstellung

Abgleich am 19. Dezember 2026 mit der Projektkonfiguration, den lokalen Consent-Tests und dem abgeschlossenen AV-Vertrag. Der Entwurf bleibt wegen der gekennzeichneten offenen Punkte unveröffentlicht. Quellen:

- [DSGVO, amtliche Veröffentlichung](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679), insbesondere Art. 5 bis 7, 12 bis 22, 25, 28, 30, 32 und 44 ff.
- [§ 25 TDDDG](https://www.gesetze-im-internet.de/ttdsg/__25.html).
- [DSK: Orientierungshilfe Digitale Dienste](https://www.datenschutzkonferenz-online.de/media/oh/OH_Digitale_Dienste.pdf).
- [PostHog: Kontrolle der Datenerfassung und IP-Verarbeitung](https://posthog.com/docs/privacy/data-collection).
- [PostHog: Datenverarbeitungsvertrag](https://posthog.com/dpa) und [Unterauftragsverarbeiter](https://posthog.com/subprocessors).

- [nginx: Zugriffsprotokoll und Standardformat](https://nginx.org/en/docs/http/ngx_http_log_module.html).
- [Cloudflare: Tunnel-Protokollierung](https://developers.cloudflare.com/tunnel/observability/).
