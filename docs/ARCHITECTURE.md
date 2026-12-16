# Architektur / Architecture

HOMARA ist ein Flask-Monolith mit SQLite, Jinja-Templates und JavaScript. / HOMARA is a Flask monolith using SQLite, Jinja templates and JavaScript.

| Bereich / Area | Dateien / Files |
| --- | --- |
| Web, API, Datenmodell / Web, API, data model | `app.py` |
| Optionale lokale Assistenz / Optional local assistant | `agata/`, `services/`, `llm.py` |
| Oberfläche / Interface | `templates/`, `static/` |
| Lokale Vorschau / Local preview | `run_demo.py`, `examples/demo-data.json` |
| Prüfungen / Checks | `tests/` |

Die öffentliche Ausgabe verwendet generische Nutzerbezeichner, neutrale Startvorgaben und keine vorgegebene Biografie. Laufzeitdaten werden erst beim Start erzeugt und gehören nicht in Git. / The public edition uses generic user identifiers, neutral defaults and no seeded biography. Runtime data is created at startup and must not be committed.

Die ursprüngliche Installation wird durch diese Ausgabe nicht verändert. / This edition does not modify the original installation.
