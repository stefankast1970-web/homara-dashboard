# Installation und Betrieb / Installation and operation

## Deutsch

Für die Vorschau genügt der Demostart in der README. Er benötigt keine API-Keys, keine persönlichen Dateien und keinen laufenden Ollama-Server. Zuerst eine virtuelle Python-Umgebung erzeugen und `requirements.txt` installieren.

Die direkte Paketliste ist auf die geprüften Versionen festgelegt. Transitive Abhängigkeiten werden von pip aufgelöst. Die Prüfung unter Windows ersetzt keinen eigenen Linux-/macOS-Test.

### Eigene lokale Installation

1. `config.example.json` nach `config.json` kopieren. Eigene Schlüssel und Pfade ausschließlich dort eintragen.
2. `HOMARA_TAILSCALE_USERS` auf die eigene Tailscale-Anmeldeadresse setzen oder `data/tailscale_auth.json` mit einer eigenen `allowed_users`-Liste anlegen. Diese Dateien nicht committen.
3. HOMARA mit `python app.py` auf `127.0.0.1:5050` starten und über eine private, authentisierte Tailscale-Serve-Konfiguration bereitstellen. Keine fremden Clients direkt an den Backend-Port lassen: Die Anwendung vertraut den vom Gateway gesetzten Identitätsheadern.
4. `HOMARA_LOCAL_DEMO` im normalen Betrieb nicht setzen. Der Demostarter ist nur für lokale, erfundene Daten gedacht. Nicht vor einen öffentlichen Reverse Proxy schalten.

`HOMARA_DATA_DIR` verschiebt sämtliche Laufzeitdaten; `HOMARA_DB_FILE`, `HOMARA_NOTE_ATTACHMENTS_DIR` und `HOMARA_CONFIG_FILE` erlauben getrennte Pfade. Vor dem Import der Anwendung setzen. Standardmäßig liegen die Daten im Projektordner unter `data/`.

Ollama, Wetter-API, Recherche, Sprachausgabe und Cast sind optional. Die öffentliche Beispielkonfiguration enthält keine funktionierenden Schlüssel, keine privaten Geräte und keine Sprachmodelle. Beispielstadt im normalen Wettercode ist Berlin; dies ist eine neutrale Vorgabe, kein Nutzerstandort. Die Demo zeigt frei erfundenes Wetter in Demostadt.

### Grenzen

Für privaten, vertrauenswürdigen Betrieb vorgesehen. Der Flask-Entwicklungsserver und lokale Integrationen sind keine Absicherung für einen öffentlichen Internetdienst. Unter anderem existieren Datei-, URL- und Sprachwerkzeuge mit Zugriff auf lokale Ressourcen. Der mitgelieferte Zugriffsschutz ist kein vollständiges Hosting-Sicherheitskonzept.

Windows-Widget-Prototypen, Android-APK, private Voice-Trainingsumgebungen und frühere Installationsskripte sind nicht enthalten. Die Kern-Weboberfläche läuft ohne diese Komponenten.

## English

Use the README demo command for a local preview. It needs no API keys or personal files. Direct dependencies are pinned to the tested versions; pip resolves transitive dependencies.

Normal mode uses `config.json` and requires an explicit Tailscale allowlist. It binds to `127.0.0.1:5050` and trusts identity headers supplied by the private gateway. Keep the backend inaccessible to untrusted clients. Do not set `HOMARA_LOCAL_DEMO` during regular operation or proxy the demo publicly.

Set `HOMARA_DATA_DIR` before application import to isolate runtime storage. Database, attachment and configuration paths can be overridden separately. Optional integrations and models require their own installation. The public package intentionally excludes desktop widget prototypes, Android binaries and private voice-training assets.

This is a prototype for trusted local use, not a publicly hosted multi-user service. Windows behavior was checked; Linux/macOS startup instructions have not been independently executed here.
