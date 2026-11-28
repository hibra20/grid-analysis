# Messungen zum Datenmodell (DATA-01 bis DATA-08)

Nur auf **Kopien** der Ergebnisdatenbanken ausführen. Keines der Skripte ändert die übergebene Datei.

    backend/.venv/bin/python benchmarks/data-model/n1_storage.py <kopie.sqlite3> --work <neuer Ordner> --scale 1
    backend/.venv/bin/python benchmarks/data-model/n1_storage.py <kopie.sqlite3> --work <neuer Ordner> --scale 4 \
        --out benchmarks/data-model/results/n1_storage_x4.json
    backend/.venv/bin/python benchmarks/data-model/inventory.py <kopie.sqlite3> [...] --work <neuer Ordner>

- `n1_storage.py`: n-1-Rohdaten in SQLite (heute, mit Index, Ganzzahlschlüssel) und Parquet. Braucht bei Faktor 4
  vorübergehend rund 10 GB im Arbeitsordner; läuft einige Minuten. SQLite-Abfragen werden nach 60 s abgebrochen.
  Während der Messung den Rechner nicht anders belasten.
- `inventory.py`: Bestandszahlen (Identität, Messgrößen, Zustände, Topologie, Karten); der Probelauf der heutigen
  Asset-Zuordnung läuft auf einer weiteren Kopie.
- `results/`: Messergebnisse vom 28.11.2026.

Bewertung: [Entwurf](../../docs/superpowers/specs/2026-11-28-data-01-08-entwurf.md).
