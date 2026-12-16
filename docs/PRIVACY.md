# Datenschutz / Privacy

## Deutsch

Diese Ausgabe wurde aus ausgewählten Quelldateien aufgebaut. Eine frühere Git-Historie wurde nicht übernommen. Lokale Konfiguration, Nutzdaten, Bilder, Anhänge, Stimmen, Modellgewichte, Protokolle und Caches sind ausgeschlossen. Persönliche Angaben und fest eingebaute Erinnerungen wurden aus dem Quellcode entfernt. Der öffentliche GitHub-Autorenname im Lizenztext ist beabsichtigt.

`examples/demo-data.json` enthält eigens erfundene Projekte, Aufgaben und eine Willkommensnotiz. Der Demostarter erzeugt daraus eine neue Datenbank. Es werden keine Daten aus einer anderen HOMARA-Installation importiert. Er verweigert vorhandene Datenordner ohne eigene Demo-Markierung.

Die Datei `.gitignore` schließt Laufzeitdaten aus. Sie ersetzt keine Inhaltsprüfung: Screenshots, Beispielkonfigurationen, Testfälle und Dokumentation müssen vor einem späteren Upload ebenfalls geprüft werden. Keine vorhandene private Git-Historie in ein öffentliches Repository übernehmen.

In einer eigenen Installation sind `config.json`, `data/`, SQLite-Dateien, Notizanhänge, Kalender, ToDos, Haushaltsdaten, Bilder, Standortdaten und der Assistenzspeicher privat. Stimme, Bilder und KI-Modelle sind nicht Teil dieser Veröffentlichung. Optionale externe Dienste erhalten nur Daten, wenn sie separat eingerichtet und verwendet werden. Die enthaltene Demo verhindert ausgehende HTTP-Aufrufe.

## English

This edition contains selected source files and no previous Git history. Runtime configuration, user data, attachments, images, voices, model weights, logs and caches are excluded. Personal literals and seeded memories were removed. The public GitHub author identity in the license is intentional.

The demo creates its own database from deliberately fictional fixtures. It does not import an existing installation. Unmarked nonempty directories are rejected. Generated files belong under ignored runtime directories.

Before a later upload, inspect screenshots, examples, tests and documentation as well as databases and configuration. Do not copy private Git history into a public repository. Optional services and models are separate installations with their own privacy behavior; outgoing HTTP requests are blocked in this demo.
