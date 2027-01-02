# Discord-Konto

Die Konto-Seite meldet jeden Nutzer mit seinem eigenen Discord-Konto an. Der Login wird vom
Interface auf `morgenschiss.de` betreut. Er ist unabhängig von freiwilliger Nutzungsanalyse.
Anmelden schaltet keine Analyse ein und verbindet keine bisherigen Analysekennungen mit dem Konto.

## In der App

Das Zahnrad oben rechts öffnet auf jeder Seite das Einstellungsmenü. Seine erste Zeile zeigt Profilbild und Discord-Namen oder „Nicht angemeldet“ und öffnet die Kontoseite. Dort stehen „Login with Discord“, nach der Anmeldung die Sitzungsdetails, „Abmelden“ und die Kontolöschung. Darunter folgen die Einstellungen der offenen Seite, am Ende „Erweiterte Einstellungen“ für die ganze App. „Im Browser mit Discord fortfahren“
öffnet die Anmeldung außerhalb der App. Die App wartet höchstens fünf Minuten auf die Antwort.
Die Zustimmung bei Discord umfasst Identität, Mitgliedschaft und Beitritt zum BLECHTRIBE-Discord.
Abbrechen beendet das Warten und widerruft den offenen Anmeldevorgang beim Server. Eine spätere
Antwort meldet dieses Fenster nicht mehr an. Ist der Server dabei nicht erreichbar, meldet die App
den Fehler und versucht den Widerruf vor dem nächsten Anmeldevorgang erneut.

Nach erfolgreicher Anmeldung zeigt die Seite den Discord-Namen, das Profilbild und die vom Server
bestätigte Rolle. Jeder hat ein eigenes Konto. Ein Moderator ist nicht automatisch Administrator.
Der Administrator wird über eine Liste von Discord-Kennungen in der Server-Konfiguration festgelegt;
eine Einstellung im Browser kann diese Berechtigung nicht erteilen.

„Mein Profil“ lädt den Entwurf des angemeldeten Kontos aus dem Kontodienst. Der Name kommt von
Discord. Beim Speichern wird die Kurzbeschreibung mit bis zu drei Links und der gewählten
Sichtbarkeit übertragen. Ein alter lokaler Entwurf wird beim Öffnen vorausgefüllt, wenn noch
kein Profil auf dem Server gespeichert ist. Nach erfolgreichem Speichern wird die lokale Kopie
entfernt.

„Vorschau“ zeigt auch ungespeicherte Änderungen. „Besucheransicht“ lädt den gespeicherten Stand
und bietet nach dem ersten Speichern einen Profil-Link. Besucher brauchen kein GELUMPE-Konto.
Bei „Privat“ sehen sie nur den Namen. Bei „Öffentlich“ sehen sie auch Kurzbeschreibung und Links.
Die Linkkarten stehen unter der Kurzbeschreibung, bei genügend Platz bis zu drei nebeneinander.
Beim Löschen des Kontos werden das gespeicherte Profil und ein etwaiger lokaler Entwurf entfernt.

Die Sitzung gilt höchstens 30 Tage ab Anmeldung. Benutzung und Neuladen verlängern diese Frist
nicht. Beim Start stellt die App die Anmeldung wieder her und lässt Identität und Rechte erneut
vom Server bestätigen. Eine abgelaufene oder widerrufene Sitzung wird verworfen; bei einem
vorübergehenden Verbindungsfehler bleibt die gespeicherte Anmeldung für einen neuen Versuch erhalten.

Auf der Website liegt das Sitzungstoken in einem `Secure`- und `HttpOnly`-Cookie des API-Servers
(`__Host-blechtribe_session`, `SameSite=Lax`, `Path=/`). JavaScript erhält dieses Token nicht.
Website und API müssen über HTTPS unter derselben Site betrieben werden; der Server erlaubt
Anfragen mit Cookies nur von den ausdrücklich freigegebenen Ursprüngen. Drittanbieter-Cookie-Sperren
können eine Anmeldung von einer fremden Entwicklungsdomain verhindern. Für lokale Browserentwicklung
führt ein gesonderter, nur an `127.0.0.1` gebundener Entwicklungsserver die Konto-Anfragen über
`http://localhost` an die feste HTTPS-API weiter. Er sendet den freigegebenen Website-Ursprung an
die API und prüft lokalen Host und Ursprung. Diese Vorschau gehört nicht zum veröffentlichten Build.

Die Desktop- und Android-App speichern nur Token, API-Adresse und Ablaufzeit im Betriebssystem-Tresor:
macOS-Schlüsselbund, Windows-Anmeldeinformationsverwaltung, D-Bus Secret Service unter Linux oder
Android Keystore mit verschlüsselten SharedPreferences. Namen, Profilbilder und Rollen werden dort
nicht gespeichert. Ist der Tresor gesperrt oder nicht verfügbar, zeigt die App einen Fehler und
weicht nicht auf eine ungeschützte Datei aus. Local Storage, Session Storage, URLs und Analyse
enthalten keine Sitzungstoken.

„Abmelden“ widerruft die Sitzung auf dem Server. Schlägt das fehl, zeigt die App einen Fehler
und behauptet keine erfolgreiche Abmeldung. „Konto löschen“ verlangt eine Bestätigung und entfernt
die gespeicherten Kontodaten und alle Sitzungen. Lokale Plugins, Firmware und Dateien bleiben erhalten.

Die Rollenanzeige ist die Grundlage für spätere geschützte Funktionen. Ein Statistik-Dashboard,
Community-Uploads und die Moderationsoberfläche gehören nicht zu dieser ersten Ausbaustufe.
Der Server muss jede spätere geschützte Aktion selbst autorisieren.

## Einrichten

Das Server-Modul liegt im Interface unter `api/Blechtribe/` und `services/blechtribe/`.
Es übernimmt das vorhandene DSS-Muster für Discord-Code-Tausch, Nonce-Cookie und Rollenabfrage,
mit eigenen Konten, Sitzungstoken und Konfigurationswerten. Es benötigt keinen weiteren Auth-Anbieter.
Die vollständige Server-Konfiguration und die Endpunkte stehen dort in `docs/blechtribe-account.md`.

Der OAuth-Rückruf ist `https://morgenschiss.de/api/blechtribe/callback`.
Die bestätigte Discord-Kennung des Administrators ist `647428371579666433`, die Moderatorenrolle
hat die Kennung `1564002560548016380`. Diese Werte kommen im Interface in
`DISCORD_BLECHTRIBE_ADMIN_IDS` und `DISCORD_BLECHTRIBE_MODERATOR_ROLE_ID`. Sie sind keine
geheimen Zugangsschlüssel und werden nicht als Berechtigungsentscheidung in die App eingebaut.

Das Client-Secret ist der geheime Schlüssel der Discord-Anwendung für den Login.
Das Bot-Token gehört zum vorhandenen Blechy-Bot und wird für den Serverbeitritt verwendet.
Client-Secret und Bot-Token gehören ausschließlich in die Server-Konfiguration. Der statische
App-Build enthält weder ein Discord-Secret noch einen persönlichen PostHog-Schlüssel.

Die eingecheckte App-Konfiguration in `site/app/account-config.mjs` ist ausgeschaltet.
Beta-Versionen schalten sie selbst ein ([Anmeldung in der Beta](#anmeldung-in-der-beta)), jeden anderen Build schaltest du so frei:

```sh
GELUMPE_ACCOUNT_ENABLED=true GELUMPE_ACCOUNT_API_BASE=https://morgenschiss.de/api/blechtribe npm run build:site
```

Der normale lokale Entwicklungsserver verwendet die eingecheckte Konfiguration; Browserprüfungen
ersetzen sie gezielt durch ein Testmodul. Das Server-Modul muss getrennt über den normalen
Interface-Deploy ausgerollt werden. Der statische App-Build richtet es nicht ein.

## Anmeldung in der Beta

Der gemeinsame Site-Build aktiviert die Anmeldung für Versionen nach dem Schema
`1.5.0-beta.42` automatisch. Desktop und Android übernehmen diese Einstellung aus demselben
gebauten App-Stand, auch wenn Android durch eine ältere Workflow-Datei auf dem Hauptbranch
angestoßen wird. Beide Build-Workflows prüfen anschließend die erzeugte
`dist/app/account-config.mjs`. Fehlt die angeforderte Anmeldung oder weicht die API-Adresse ab,
schlägt der Build fehl. Reguläre Versionen und die normale Website bleiben standardmäßig
ausgeschaltet. `GELUMPE_ACCOUNT_ENABLED=false` schaltet die Anmeldung auch für eine Beta aus;
`true` erlaubt die ausdrückliche Aktivierung für einen anderen Build.

Die Anmeldung braucht das Interface-Backend aus
[PR 843](https://github.com/KuhlerBuhler/Interface/pull/843). Es ist gemergt, und die Schnittstelle unter
`https://morgenschiss.de/api/blechtribe` antwortet (`/session` ohne Anmeldung mit 401, gemessen am 2. Januar 2027). Die Beta-Veröffentlichung startet
weiterhin von Hand über den Workflow „Beta“ auf `develop`; diese Build-Einstellung veröffentlicht
selbst keine neue Version. Der Konto-Knopf öffnet die Anmeldung, ohne die Nutzungsanalyse einzuschalten.

## Lokale Vorschau mit Cookie-Anmeldung

```sh
node tools/serve-account-preview.mjs 8738
```

Öffne dafür `http://localhost:8738/#account`. Der Vorschaudienst bindet ausschließlich an
`127.0.0.1` und akzeptiert den passenden `localhost`-Host. Er liefert die Kontokonfiguration nur
für diese Vorschau eingeschaltet aus; die eingecheckte Konfiguration und öffentliche Builds
bleiben unverändert. Eine echte Anmeldung läuft über das Cookie-Modul des Interface.

Die App spricht lokal nur `/api/blechtribe` an. Der Vorschaudienst leitet ausschließlich die
begrenzten Konto-Operationen an die feste produktive HTTPS-Schnittstelle weiter und überträgt
nur das sichere Sitzungscookie, keine Bearer-Zugangsdaten. Fremde Hosts und Ursprünge werden
abgewiesen. Die Discord-Anmeldeseite und der OAuth-Rückruf bleiben direkt auf dem öffentlichen
Server; das Nonce-Cookie gehört deshalb weiterhin dorthin. Es ist kein allgemeiner Proxy.

Das hostgebundene HttpOnly-/Secure-Cookie nutzt in dieser lokalen Vorschau die Browserausnahme
für `localhost`. Eine eigene Domain, ein Tunnel und Browser-Webspeicher sind dafür nicht nötig.

## Prüfen

```sh
node --test test/account-build.test.mjs test/account.test.mjs test/account-persistence.test.mjs test/account-storage.test.mjs test/account-preview.test.mjs test/i18n.test.mjs
node --test test/e2e/account.e2e.mjs test/e2e/account-preview.e2e.mjs
```

Die Browserprüfung fängt die HTTP-Endpunkte ab. Sie prüft Anmelden, unterschiedliche Rollen,
Abmelden, bestätigtes Löschen und Abbrechen. Es werden keine echten Discord-Konten verwendet und
keine Geräte beschrieben. Native Tests verwenden ausschließlich einen simulierten Tresor und lesen
keinen persönlichen Schlüsselbund. Eine echte Anmeldung in Web, Tauri und Android bleibt nach dem Deployment
als eigene Abnahme nötig. Der Desktop öffnet HTTPS-Links mit neuem Fenster im Standardbrowser;
der Login benötigt keinen Deep Link.

Die lokale Cookie-Vorschau wird außerdem in Chrome durchgespielt: HttpOnly-/Secure-Cookie auf
localhost, Neuladen, weiterer Tab, erneut geöffneter Browserkontext und Abmelden ohne erneute
Anmeldung nach Neuladen. Die Gegenstelle ist dabei simuliert; der Test verwendet keine echten
Discord-Konten und speichert keine produktiven Zugangsdaten.

Vor Veröffentlichung müssen die Datenschutzhinweise den tatsächlich eingerichteten Konto-Dienst,
Discord, den Serverbetrieb sowie Speicher- und Löschfristen berücksichtigen.
