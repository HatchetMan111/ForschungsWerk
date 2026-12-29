# ForschungsWerk – Research Studio für Proxmox

Repo: <https://github.com/HatchetMan111/ForschungsWerk>

![Vorschaubild der Web-UI von ForschungsWerk](docs/preview.png)

Selbst gehosteter Research-Arbeitsplatz: Projekte anlegen, Threads führen, Forschungs-Workflows starten, Quellen und Artefakte ansehen – alles im Browser statt im Terminal. Als Research-Engine läuft **[Feynman](https://github.com/Companion-Inc/feynman)** (MIT) über die Pi-Runtime im RPC-Modus; als Modell-Backend dient **OpenRouter** mit einem Key, der zentral in der UI hinterlegt wird. Alle OpenRouter-Modelle sind freigeschaltet.

Ein One-Liner erstellt einen unprivilegierten Debian-13-LXC, installiert Node.js 22 + Feynman + die App als systemd-Service und verifiziert die Web-UI.

<details>
<summary>Mobile Ansicht (390 × 844)</summary>

![Mobile Ansicht von ForschungsWerk](docs/preview-mobile.png)

</details>

## Installation

Auf dem Proxmox-VE-Host als `root`:

```bash
bash -c "$(wget --no-cache --no-cookies -qLO - https://raw.githubusercontent.com/HatchetMan111/ForschungsWerk/main/install/forschungs-werk.sh)"
```

Mit Optionen direkt hinter dem schließenden Anführungszeichen:

```bash
bash -c "$(wget --no-cache --no-cookies -qLO - https://raw.githubusercontent.com/HatchetMan111/ForschungsWerk/main/install/forschungs-werk.sh)" -- --id 134 --ip 10.120.1.50/24 --gateway 10.120.1.1
```

Der Installer legt einen unprivilegierten Container mit Hostname `forschungswerk` an, wählt automatisch ein Storage mit Platzreserve und ein Debian-13/12-Template für die Host-Architektur, installiert Node.js 22.23.5 und Feynman 0.5.92 (npm, global), kopiert Backend + vorgebautes Frontend, legt den Python-venv an, erzeugt den systemd-Service, legt das Admin-Konto an und prüft `/health` vom Host aus.

### Optionen

| Option | Bedeutung | Default |
|---|---|---|
| `--id ID` | Container-ID | nächste freie ID ab `pvesh nextid` |
| `--hostname NAME` | CT-Hostname | `forschungswerk` |
| `--port PORT` | Web-UI/API-Port | `8798` |
| `--storage NAME` | Storage für das rootfs | automatisch (Thin-Pool mit Reserve bevorzugt) |
| `--rootfs GB` | Disk-Größe | `12` |
| `--cores N` | vCPUs | `2` |
| `--memory MB` | RAM | `4096` |
| `--swap MB` | Swap | `1024` |
| `--ip CIDR` / `--gateway GW` | statische IP statt DHCP | DHCP |
| `--password PW` | Root-Passwort des CTs | automatisch generiert |
| `--sshkey PFAD\|URL` | Public-Key für SSH-Login im CT | – |
| `--update` | Code/Feynman aktualisieren, Daten behalten | – |
| `--status` | Status, Version, Web-UI prüfen | – |
| `--uninstall` | Container stoppen und löschen (mit `--yes` ohne Rückfrage) | – |
| `--non-interactive` | keine Rückfragen, Defaults/Env-Variablen | – |
| `--debug` | bash-Trace für Fehlersuche | – |

Umgebungsvariablen: `CTID`, `CPU`, `RAM`, `DISK`, `SWAP`, `UNPRIV`, `BRIDGE`, `STATIC_IP`, `GATEWAY`, `STORAGE`, `CT_PASSWORD`, `APP_PASSWORD`, `SSHKEY`, `PORT`, `TZ_NAME`, `SOURCE_TARBALL_URL`.

Die Installations-Zusammenfassung nennt URL, CT-ID, Admin-Benutzername `admin` und das generierte Admin-Passwort (nur bei der Erstinstallation; bei `--update` bleibt es unverändert). Das Passwort kann später in der UI geändert werden.

## Nach der Installation

1. `http://<CT-IP>:8798` öffnen und mit `admin` + Admin-Passwort anmelden.
2. Unter **Einstellungen → OpenRouter** den API-Key eintragen. Der Key wird vor dem Speichern live gegen `https://openrouter.ai/api/v1/key` geprüft und nur serverseitig gespeichert; das Frontend sieht nur die letzten vier Zeichen.
3. Standardmodell wählen – alle OpenRouter-Modelle sind freigeschaltet, empfohlene stehen oben; Preise pro 1M Tokens und Kontextgröße werden angezeigt. Optional: OpenAlex-/Semantic-Scholar-Key und Crossref-Mail für bessere Rate-Limits.
4. **Neues Projekt** anlegen (Name, Forschungsfrage, Beschreibung). Jedes Projekt bekommt einen eigenen Ordner mit `outputs/`, `papers/`, `notes/`, `uploads/` und `.sessions/`.
5. Im Projekt einen Workflow starten oder direkt im Chat fragen.

> **Kosten:** Recherchen laufen über deinen OpenRouter-Key. Tokens und Kosten werden pro Nachricht, Thread und Projekt angezeigt; die Settings-Seite zeigt Verbrauch/Limit des Keys. `/deepresearch` und `/lit` starten parallele Researcher-Subagenten und können entsprechend Tokens verbrauchen.

## Workflows

| Workflow | Befehl | Was passiert |
|---|---|---|
| Deep Research | `/deepresearch <Thema>` | Geplante, quellenreiche Untersuchung mit parallelen Researcher-Agenten und Zitatprüfung; schreibt Bericht + Provenance |
| Literaturreview | `/lit <Thema/Lab/Autor>` | Überblick mit Konsens, Widersprüchen, offenen Fragen |
| Zusammenfassen | `/summarize <Quelle>` | Zusammenfassung von Paper, Repo, URL oder PDF (`uploads/…`) |
| Review | `/review <Paper/Entwurf>` | Kritik mit Schweregraden und Überarbeitungsplan |
| Code-Audit | `/audit <Paper/Repo>` | Behauptungen im Paper vs. öffentlichen Code prüfen |
| Quellenvergleich | `/compare <Thema>` | Vergleichsmatrix mehrerer Quellen |
| Paper-Draft | `/draft <Thema>` | Paper-artiger Entwurf aus vorhandenen Ergebnissen |
| ML-Rezept | `/recipe <Aufgabe>` | Rangfolge umsetzbarer Trainingsrezepte mit Datensätzen/Code |
| Replikation | `/replicate <Paper/Claim>` | Replikationsplan; Feynman fragt vor der Ausführung nach Bestätigung |
| Autoresearch | `/autoresearch <Idee>` | Begrenzte Experiment-Schleife; Feynman fragt vor dem Start nach Bestätigung |

Die Workflows sind Feynmans eigene Prompt-Templates; ForschungsWerk sendet sie als Prompt in den laufenden RPC-Prozess. Bestätigungsdialoge von Feynman erscheinen als Modal bzw. im Chat. Dateien, die Feynman schreibt (Berichte, Pläne, Drafts, Provenance), erscheinen sofort unter **Artefakte** mit Vorschau für Markdown, Code, Bilder und PDFs.

## Funktionen

- **Projekte & Threads:** Projekte anlegen/bearbeiten/archivieren/löschen; pro Projekt mehrere Threads mit eigenem Verlauf, Modell und Thinking-Level; Sessions werden in Feynmans JSONL-Sessiondateien geführt und beim nächsten Lauf fortgesetzt.
- **Live-Chat:** Streaming-Antworten per SSE, Markdown + GFM + KaTeX + Code-Highlighting, einklappbarer Denkprozess, Tool-/Subagent-Karten (Argumente, Ergebnis, Laufzeitstatus), Abort, Fehleranzeige, Token-/Kostenanzeige pro Nachricht.
- **Workflow-Leiste:** alle zehn Feynman-Workflows als Chips mit Eingabedialog.
- **Artefakte:** Dateibaum pro Projekt, Vorschau, Download, Upload (PDF, Bilder, Text bis 50 MB) in `uploads/`.
- **Kosten & Usage:** Tokens/Kosten pro Lauf/Thread/Projekt aus Pi-Events; OpenRouter-Key-Status (Label, Verbrauch, Limit) in den Einstellungen.
- **Einstellungen:** OpenRouter-Key, Standardmodell, Thinking-Level, optionale Quellen-Keys, Passwortwechsel, Systeminfos (App-Version, Feynman-Version).
- **Auth:** ein Admin-Konto, Session-Cookies (HttpOnly, SameSite=Lax), Rate-Limit für Login, Origin-Prüfung für schreibende API-Aufrufe, Passwortwechsel beendet andere Sitzungen.
- **PWA:** Manifest, Icons (192/512/maskable), Service Worker, Offline-Banner; online-only, weil Recherche Server und OpenRouter braucht. Die App-Shell ist offline gecacht, API-Aufrufe liefern eine klare Offline-Meldung statt weißer Seite.
- **Ressourcen-Limits:** maximal 2 gleichzeitige Läufe (`FW_MAX_CONCURRENT`), inaktive Feynman-Prozesse werden nach 15 Minuten beendet (`FW_IDLE_TIMEOUT`), pro Thread nur ein aktiver Lauf.

### Weitere Ansichten

<details>
<summary>Artefakte, Übersicht und Einstellungen</summary>

![Artefakte mit Markdown-Vorschau](docs/preview-artifact.png)

![Projekt-Übersicht](docs/preview-overview.png)

![Einstellungen](docs/preview-settings.png)

</details>

## Architektur

```
Browser (React + Vite PWA, deutsche UI)
   │ REST + SSE (Cookies)
FastAPI-Backend (Auth, Projekte, Threads, Artefakte, Settings, Kosten)
   │ persistiert in SQLite + Projektordnern
   │ JSONL stdin/stdout – ein Feynman-RPC-Prozess pro aktivem Thread
Feynman CLI 0.5.92 --mode rpc (Pi-Runtime, cwd = projects/<id>)
   │
OpenRouter + arXiv / OpenAlex / Semantic Scholar / PubMed / Crossref / Web
```

- **Warum RPC?** Feynman hat keine Web-UI und keinen Server-Modus (`feynman serve` wurde in v0.4.0 entfernt). Die Pi-Runtime darunter bietet aber einen dokumentierten RPC-Modus (JSONL über stdin/stdout) für genau solche Integrationen: Prompts, Streaming-Events, Tool-Aufrufe, Sessions, Modell-/Thinking-Wechsel, Abort und Usage. ForschungsWerk ist ein schlanker Adapter darauf – keine Neuimplementierung der Research-Logik.
- **Prozessmodell:** pro Thread ein langlebiger Feynman-Prozess, lazy gestartet, nach Leerlauf beendet und über die Sessiondatei fortgesetzt. Ein globales Semaphore begrenzt gleichzeitige Läufe; Events werden normalisiert, in SQLite persistiert und per SSE an den Browser gestreamt. Bei Reload mitten im Lauf liefert der Snapshot den bis dahin gepufferten Text.
- **Konfiguration:** eigenes `FEYNMAN_HOME` unter `/var/lib/forschungswerk/feynman-home`; das Backend schreibt `settings.json` selbst (kein interaktives `feynman setup`). API-Keys werden als Umgebungsvariablen an den Kindprozess gegeben; `FEYNMAN_TELEMETRY=off` ist gesetzt. Ein `FW_MODEL_PROVIDER`-Override (Default `openrouter`) erlaubt Tests gegen lokale OpenAI-kompatible Provider.
- **Daten:** `/var/lib/forschungswerk/forschungswerk.sqlite3` (Nutzer, Sessions, Settings, Projekte, Threads, Runs, Nachrichten, Tool-Calls) und `/var/lib/forschungswerk/projects/<id>/` (Artefakte, Sessions, Uploads). Beides bleibt bei `--update` erhalten.

### Backup

Vor Updates/Änderungen reicht ein Snapshot des CTs oder ein Backup von `/var/lib/forschungswerk` (DB + Projekte + Feynman-Home). Artefakte und Sessions liegen dort vollständig; der OpenRouter-Key steckt in der SQLite-DB (`settings`, Dateirechte 600).

## Offline- und PWA-Verhalten

ForschungsWerk ist **online-only**: Recherche, Chat, Artefakte und Einstellungen brauchen den Server im Heimnetz. Der Service Worker cached die App-Shell (JS/CSS/Icons/Fonts) und zeigt offline die App mit einem roten Banner „Offline – ForschungsWerk benötigt den Server im Heimnetz“ sowie einer klaren Fehlermeldung bei API-Aufrufen statt einer weißen Seite. Es werden keine API-Antworten gecacht (keine Auth-/Projektdaten im Cache).

Volle PWA-Installierbarkeit (Service Worker, Chrome-Install-Prompt) braucht einen Secure Context, also HTTPS oder `localhost`. Über `http://<CT-IP>:8798` im LAN funktionieren Manifest, Icons und „Zum Home-Bildschirm“ auf iOS, aber kein Service Worker. Für Handy-Installation mit Offline-Shell einen HTTPS-Reverse-Proxy (Caddy/nginx, interne CA oder Tailscale) davorschalten; der Test in `harness/ui_check.py` nutzt dafür einen SSH-Tunnel auf `localhost`.

## Sicherheit & Grenzen

- **Nur LAN / vertrauenswürdige Nutzer:** Der Dienst startet Research-Agenten, die Shell-Befehle im Container ausführen dürfen (Feynman-Funktion für Werkzeuge/Skripte). Der Container ist unprivilegiert und gehärtet, aber nicht als Multi-Tenant-Dienst oder für direkte Internet-Exposition gedacht. Ein Admin-Konto, kein Mehrbenutzer-Betrieb.
- **OpenRouter-Key** wird serverseitig in der DB gespeichert, nie vollständig an das Frontend zurückgegeben und nicht geloggt. Der Key wird beim Speichern validiert; `FW_ALLOWED_ORIGINS` kann zusätzliche Origins für Schreibzugriffe erlauben.
- **Feynman-Version gepinnt:** Installer installiert `@companion-ai/feynman@0.5.92`, getestet gegen diese Version. Ein Update sollte nur nach grünen Backend-/UI-Tests erfolgen (`install/forschungs-werk.sh` anpassen).
- **Kein Multi-User, kein Zotero-MCP, keine geplanten Läufe** in v1 – bewusst schlank; Feynman selbst unterstützt weitere MCP-Server per `feynman mcp add`.
- **Kosten:** Kein hartes Kostenlimit in der App; OpenRouter-Key-Limits nutzen. Sehr große `/deepresearch`-Läufe können viele Tokens verbrauchen.

## Update, Status, Deinstallation

```bash
# Update über denselben veröffentlichten One-Liner
bash -c "$(wget --no-cache --no-cookies -qLO - https://raw.githubusercontent.com/HatchetMan111/ForschungsWerk/main/install/forschungs-werk.sh)" -- --update

# Status
bash -c "$(wget --no-cache --no-cookies -qLO - https://raw.githubusercontent.com/HatchetMan111/ForschungsWerk/main/install/forschungs-werk.sh)" -- --status

# Deinstallieren (Container inkl. Daten)
bash -c "$(wget --no-cache --no-cookies -qLO - https://raw.githubusercontent.com/HatchetMan111/ForschungsWerk/main/install/forschungs-werk.sh)" -- --uninstall
```

`--update` lädt den aktuellen `main`-Tarball, installiert Backend/Frontend neu, aktualisiert Feynman auf die gepinnte Version, lässt `/var/lib/forschungswerk` unberührt und startet den Dienst neu.

## Tests & Live-Nachweis

**Lokal (2026-12-29):**
- **pytest:** 16/16 grün – Auth/Login/Rate-Limit/Passwortwechsel, Settings-Validierung, Projekte/Threads/Artefakte (inkl. Pfad-Traversal-Schutz), OpenRouter-Key-/Modelllogik gegen lokalen Mock, kompletter Prompt-Flow gegen `fake_feynman.py` (Streaming, Thinking, Tool-Call, Artefakt, Sessiondatei, Kosten), Bestätigungsdialog (`/replicate` + UI-Response), Abort und Konflikt (409 bei parallelem Prompt).
- **Echtes Feynman 0.5.92 + lokales Mock-LLM:** Backend-Integrationstest über den vollständigen RPC-Weg – Health meldet `feynman_version: 0.5.92`, Prompt wird gestreamt, Antwort + Usage (17 Tokens) + Sessiondatei werden gespeichert.
- **Playwright `harness/ui_check.py`:** **159 PASS / 0 FAIL** – Login, Projektanlage, automatischer Thread, Workflow-Modal, Modellwahl, Deep-Research-Lauf gegen Fake-Feynman, Tool-Karte, Markdown-Artefakt; Überlauf-Checks über 768/1024/1280/1440/1920 px und 320/360/375/390/414/430 px; Inputs ≥ 16 px und Touch-Ziele ≥ 40 px mobil; Sidebar-Drawer; Manifest/Icons/Apple-Metas/Service Worker; Offline-Shell mit Offline-Banner.
- **Mock-PVE-Harness:** **201 passed / 0 failed** – u. a. One-Liner-Formen (`$0`-Fallback, `--`, Copy-Paste-Quotes), Storage-Wahl mit Reserve/Fallback, Template-Arch-Filter, ID-Kollision mit VM, `pct create`-Argumente, gepushtes Inner-Script (Syntax + erwartete Schritte), Update erhält Port/Daten, gestoppter CT wird gestartet, Status, Uninstall-Schutz.
- **shellcheck** (`-S warning`) für Installer, Inner-Script und Harness: sauber.

**Live auf ProxSmartHome (2026-12-29, Proxmox VE 9.1.1, Commit `9058e38`):**
- **Installation über den veröffentlichten One-Liner:** Exit 0. Der Installer wählte **CT 200 `forschungswerk`** mit **10.120.1.37** (DHCP), Storage `local` (Fallback, da der Thin-Pool weniger als 25 % frei hatte; Warnung im Log), 2 vCPU, 4096 MB RAM, 1024 MB Swap, 12 GB Disk, unprivilegiert, `onboot=1`, `nesting=1,keyctl=1`. Admin-Konto wurde angelegt und in der Zusammenfassung ausgegeben; `/health` meldete `{"status":"ok","app":"ForschungsWerk","version":"1.0.0","feynman_version":"0.5.92","configured":false}`.
- **Playwright `harness/ui_check.py` gegen die Live-Instanz:** **156 PASS / 0 FAIL / 1 WARN** (der Hinweis ist der absichtlich übersprungene funktionale Workflow-Lauf, weil noch kein OpenRouter-Key hinterlegt ist – den echten Lauf testet der Nutzer selbst). Abgedeckt: Login, Projektanlage, automatischer Thread, deaktivierte Workflow-Chips + Setup-Hinweis ohne Key, Modellwahl (443 Modelle), Layout 320–1920 px ohne Überlauf, Touch-Ziele/Inputs, Manifest/Icons/Metas, Service Worker und Offline-Shell mit Offline-Meldung über einen SSH-Tunnel auf `localhost`.
- **Reboot-Test:** `pct reboot 200` → Exit 0; Dienst `forschungswerk` wieder `active`, `/health` vom Host HTTP 200, IP unverändert, Uptime zurückgesetzt.
- **Update-Test:** veröffentlichter One-Liner mit `-- --update` → Exit 0. Admin-Passwort-Hash, Nutzer, Projekte/Threads und Projektordner blieben unverändert; die ausgelieferten Dateien (`main.py`, `index.html`, CSS-Bundle) stimmen per SHA256 mit dem lokalen Stand überein; Dienst und `/health` grün.
- Die während der UI-Checks angelegten Testprojekte wurden danach gelöscht; die Live-Instanz ist leer, ohne Key und bereit für den ersten eigenen OpenRouter-Lauf.

## Entwicklung

```bash
# Backend-Tests (benötigt ein sauberes pytest ohne fremde Plugins)
cd app/backend
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q

# Frontend bauen (dist/ wird mitgepusht und vom Installer kopiert)
cd app/frontend
npm install
npm run build

# Mock-PVE-Harness (kein Proxmox nötig)
bash harness/run.sh

# UI-/PWA-/Offline-Check gegen eine laufende Instanz
python3 harness/ui_check.py --base http://127.0.0.1:8798 --localhost-base http://localhost:8798 --password '<admin-pw>'
```

**Lokale Entwicklung:** Backend mit `FW_DATA_DIR=/tmp/fw-dev/data FW_SKIP_OPENROUTER_CHECK=1 FW_ADMIN_PASSWORD=testpass123 FW_FEYNMAN_BIN=$PWD/app/backend/tests/fake_feynman.py uvicorn forschungswerk.main:app --port 8798` starten, Frontend mit `npm run dev` (Proxy auf 8798) oder gebautem `dist/`.

## Danksagung / Lizenzen

- **Feynman** von Companion-Inc (<https://github.com/Companion-Inc/feynman>, MIT) – Research-Agent, Prompts, Skills und Subagenten.
- **Pi** von Earendil Works (<https://github.com/earendil-works/pi>) – Agent-Runtime mit RPC-/JSON-Modus.
- Frontend: React, Vite, react-markdown, KaTeX, highlight.js, lucide-react. Backend: FastAPI, uvicorn, httpx, SQLite.

ForschungsWerk steht unter der MIT-Lizenz (siehe [LICENSE](LICENSE)).
