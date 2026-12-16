# HOMARA


> **Mit KI-Unterstützung entwickelt.** Dieses Projekt ist mit KI-Unterstützung entstanden, einschließlich der Arbeit am Quellcode und an der Dokumentation.
>
> **Developed with AI assistance.** This project was developed with AI assistance, including work on the source code and documentation.

> **Bisher lokal auf meinem Windows-Rechner mit Python 3.13.5 geprüft.** Andere Betriebssysteme, Python-Versionen und Installationen sind bisher ungetestet.
>
> **Checked locally on my Windows computer with Python 3.13.5.** Other operating systems, Python versions and installations have not been tested so far.

**Ein lokales Dashboard für Notizen, Aufgaben und einen klaren Blick auf den Tag.**

[Deutsch](#deutsch) · [English](#english) · [Datenschutz / Privacy](docs/PRIVACY.md) · [Installation](docs/INSTALLATION.md)

![HOMARA-Projektübersicht mit erfundenen Demodaten / Projects with fictional sample data](docs/images/homara-projects.png)

## Deutsch

HOMARA verbindet Notizbücher, Wochenaufgaben, Projekte, Kalender, Fokuszeiten, Einkauf und Haushaltsbuch in einer Weboberfläche. Wetter, Nachrichten und lokale KI über Ollama sind optionale Anbindungen.

Dies ist eine eigenständige öffentliche Ausgabe eines persönlichen Projekts. Sie enthält eine lokal startbare Demo mit **ausschließlich erfundenen Daten**. Persönliche Konfigurationen, Datenbanken, Bilder, Audio und Chatverläufe gehören nicht zum Paket. Die Standardassistenz ist neutral; ein Nutzerprofil wird nicht vorgegeben.

### Demo starten

Getestete Umgebung: Windows mit Python 3.13.5. Für andere Python-Versionen liegt bisher kein Testnachweis vor.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run_demo.py
```

Die Linux-/macOS-Befehle wurden nicht ausgeführt; dort wäre statt `.venv\Scripts\python.exe` der Befehl `.venv/bin/python` zu verwenden. Danach **http://127.0.0.1:5055** öffnen. Unter Windows startet anschließend auch `Start-Demo.cmd` die Demo.

Die Demo bindet nur an die lokale Loopback-Adresse. Wetter und Nachrichten sind Musterwerte; externe HTTP-Aufrufe, lokale KI, Sprachausgabe und geplante Hintergrunddienste werden im Demo-Start nicht verwendet. Änderungen bleiben lokal unter `data/demo/`. Beim nächsten Start werden Demoeinträge nicht erneut angelegt. Für einen frischen Durchlauf `python run_demo.py --data-dir data/demo-neu` verwenden; der Ordner muss leer sein oder bereits eine HOMARA-Demo enthalten.

### Was das Projekt zeigt

- Einfache Flask-Anwendung mit SQLite und HTML/CSS/JavaScript.
- Verknüpfte Aufgaben, Projekte und Fokuszeiten.
- Notizbücher mit Anhängen und Papierkorb.
- Alltagshilfen für Einkauf, Planung und Haushaltsübersicht.
- Optionale Integrationen, die sich unabhängig von den Grundfunktionen einrichten lassen.

### Stand und Grenzen

Die bisherige Prüfung umfasst 34 automatisierte Tests sowie die Antworten von Demo-Seiten und APIs auf meinem Windows-Rechner. Für das Vorschaubild wurden die tatsächliche Vorlage und erfundene API-Demodaten lokal im Browser gerendert. Ein vollständiger interaktiver Browsertest, ein Langzeittest und die optionalen Integrationen mit Ollama, Recherche, Sprachausgabe und Cast wurden für diese öffentliche Ausgabe nicht durchgängig geprüft. Auch eine frische Installation auf einem anderen Rechner wurde noch nicht getestet.

Das Projekt entwickelt sich weiter. Die Oberfläche ist überwiegend deutsch. Flask bleibt ein Monolith; größere Teile des Prototyps liegen noch in `app.py`. Die normale Anwendung setzt einen korrekt konfigurierten privaten Tailscale-Zugang voraus und verweigert ohne Freigabe den Zugriff. **Die Demo ist kein öffentlich gehosteter Dienst und keine Mehrbenutzerlösung.** Für eine eigene Installation: [Installation und Betriebsgrenzen](docs/INSTALLATION.md).

### Prüfen

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

Die Tests erstellen ausschließlich lokale Testdaten. [Technischer Überblick](docs/ARCHITECTURE.md) · [Abhängigkeiten](THIRD_PARTY.md) · [MIT-Lizenz](LICENSE)

## English

HOMARA brings notebooks, weekly tasks, projects, a calendar, focus sessions, shopping and a household ledger together in a local web interface. Weather, news and local AI through Ollama are optional integrations.

This is a separate public edition of a personal project. Its runnable demo uses **fictional sample data only**. Personal configuration, databases, photographs, audio and conversations are excluded. The default assistant is neutral and starts without a seeded user biography.

### Run the demo

Tested environment: Windows with Python 3.13.5. Other Python versions have not been checked.

```sh
python -m venv .venv
# Untested Linux/macOS example; on Windows use .venv\Scripts\python.exe
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_demo.py
```

Open **http://127.0.0.1:5055**. The server binds to loopback only. Weather and news are fixtures; outgoing HTTP requests are blocked by the demo. Optional AI, voice and background workers are not started. Demo changes stay in `data/demo/`; fictional records are seeded once. Use `--data-dir data/demo-new` to start another isolated demo.

The publication checks covered 34 automated tests and local demo page/API responses on my Windows machine. The preview was rendered from the actual template with fictional API data. A complete interactive browser workflow, long-term operation, optional Ollama/search/voice/Cast integrations and a clean installation on another computer have not been verified for this public edition.

The interface is mostly German. This remains an evolving Flask/SQLite prototype for trusted local use. Normal mode retains private Tailscale authentication and denies access without an allowlist; demo mode must never be exposed through a public proxy. See [installation](docs/INSTALLATION.md), [privacy](docs/PRIVACY.md) and [architecture](docs/ARCHITECTURE.md).

The project's own files use the [MIT License](LICENSE). Dependencies and optional services keep their own licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
