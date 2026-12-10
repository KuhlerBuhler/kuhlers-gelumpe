# Discord-Konto

Die Konto-Seite meldet jeden Nutzer mit seinem eigenen Discord-Konto an. Der Login wird vom
Interface auf `morgenschiss.de` betreut. Er ist unabhängig von freiwilliger Nutzungsanalyse.
Anmelden schaltet keine Analyse ein und verbindet keine bisherigen Analysekennungen mit dem Konto.

## In der App

Das Konto-Symbol oben rechts in der Kopfzeile öffnet die Konto-Seite. Dort startet „Mit Discord anmelden“ den Vorgang. „Im Browser mit Discord fortfahren“
öffnet die Anmeldung außerhalb der App. Die App wartet höchstens fünf Minuten auf die Antwort.
Die Zustimmung bei Discord umfasst Identität, Mitgliedschaft und Beitritt zum BLECHTRIBE-Discord.
Abbrechen beendet das Warten in der App. Eine spätere Antwort meldet dieses Fenster nicht mehr an.

Nach erfolgreicher Anmeldung zeigt die Seite den Discord-Namen, das Profilbild und die vom Server
bestätigte Rolle. Jeder hat ein eigenes Konto. Ein Moderator ist nicht automatisch Administrator.
Der Administrator wird über eine Liste von Discord-Kennungen in der Server-Konfiguration festgelegt;
eine Einstellung im Browser kann diese Berechtigung nicht erteilen.

Die Sitzung bleibt im Arbeitsspeicher des geöffneten App-Fensters. Sie wird nicht in Local Storage,
Session Storage, der URL oder der Analyse gespeichert. Nach einem Neuladen ist eine neue Anmeldung
nötig. „Abmelden“ widerruft die Sitzung auf dem Server. Schlägt das fehl, zeigt die App einen Fehler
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
Der veröffentlichte Build wird erst nach Einrichtung und Prüfung des Servers freigeschaltet:

```sh
GELUMPE_ACCOUNT_ENABLED=true GELUMPE_ACCOUNT_API_BASE=https://morgenschiss.de/api/blechtribe npm run build:site
```

Der normale lokale Entwicklungsserver verwendet die eingecheckte Konfiguration; Browserprüfungen
ersetzen sie gezielt durch ein Testmodul. Das Server-Modul muss getrennt über den normalen
Interface-Deploy ausgerollt werden. Der statische App-Build richtet es nicht ein.

## Prüfen

```sh
node --test test/account.test.mjs test/i18n.test.mjs test/e2e/account.e2e.mjs
```

Die Browserprüfung fängt die HTTP-Endpunkte ab. Sie prüft Anmelden, unterschiedliche Rollen,
Abmelden, bestätigtes Löschen und Abbrechen. Es werden keine echten Discord-Konten verwendet und
keine Geräte beschrieben. Eine echte Anmeldung in Web, Tauri und Android bleibt nach dem Deployment
als eigene Abnahme nötig. Der Desktop öffnet HTTPS-Links mit neuem Fenster im Standardbrowser;
der Login benötigt keinen Deep Link.

Vor Veröffentlichung müssen die Datenschutzhinweise den tatsächlich eingerichteten Konto-Dienst,
Discord, den Serverbetrieb sowie Speicher- und Löschfristen berücksichtigen.
