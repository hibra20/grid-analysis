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

## Begrenzter n-1-Writer

```sh
backend/.venv/bin/python benchmarks/data-model/n1_stream.py <quelle.sqlite3> \
  --work /tmp/gridlens-n1-stream-new --out /tmp/n1-stream.json --scales 1 4
```

`n1_stream.py` liest die Quelle schreibgeschützt, schreibt 50.000-Zeilen-Batches und prüft sämtliche
nativen Fakten nach dem Dekodieren. Es misst Schreiben, Peak-RSS und eine Dateibündel-Kopie mit
Prüfsummenprüfung. Das Experiment ist keine Datenbankmigration und erzeugt kein Multi-Source-Intelligence-Dashboard-Archiv.
Faktor vier vervielfacht Werte zeitversetzt; Metadaten werden ebenfalls als Parquet geschrieben.
Die Ergebnisse sind daher nicht unmittelbar mit dem älteren Speichervergleich oder dem geplanten
SQLite-Metadatenlayout gleichzusetzen. Je Größe liegt ein Lauf vor; produktive parallele Leser,
Archivwiederherstellung und neue Anschluss-/Qualitätsdimensionen benötigen eigene Abnahmen.

Rohwerte: `results/n1_stream.json`; Einordnung: [Produktionsmessungen](../../docs/PERFORMANCE_ARCHITECTURE.md).
