# Externe Integrationsbeispiele

Diese Dateien enthalten ausschließlich synthetische Werte. Hauptvertrag: [BACKEND_DATA_CONTRACT.md](../../docs/BACKEND_DATA_CONTRACT.md).

- `n0-run.json`: gültiger Source-neutral-QDS-Referenzlauf (REF).
- `outage-run.json`: QDS-Falllauf (OUTAGE) bei Freischaltung von Line B.
- `n1-rows.json`: Adapter-Eingabe für dieses Beispielskript mit N-1-Referenz und `(n-1)'`-Fall. **Kein vorhandenes HTTP-N-1-Uploadformat.**
- `redispatch.csv`: explizite Stundenmengen und Preise, einschließlich `REF:ref-1`.
- `create_database.py`: erzeugt eine neue vollständige SQLite-Beispieldatei über tatsächliche Backend-Modelle und SQL-Tabellen. Keine vorhandene Datei wird überschrieben.

Vom Repository-Stamm:

```bash
backend/.venv/bin/python examples/data-contract/create_database.py --out /tmp/external-example.sqlite3
./scripts/start-dashboard.command
```

Im Dashboard die erzeugte Datei wählen. Erwartet: ein Freischaltungsszenario, REF/OUTAGE mit je zwei Zeitpunkten, Line-A-Auslastung 80/82 % in REF und 108/110 % im Fall, zwei konvergierte Stunden pro Lauf, native N-1-Extremwerte bis 118 % bzw. 130 %, Redispatch 2,5 MWh × 100 EUR/MWh = 250 EUR gegenüber 100 EUR in REF. Die Referenzkosten-Differenz ist 150 EUR. Es sind keine Gebietsbilanzen und keine SVG-Zeichnung enthalten.

Eine passende eigene Figma-SVG kann im `maps/`-Unterordner neben der Datenbank ergänzt werden. `Line A`, `Line B`, `Bus A`, `Generator A` sind die Anzeigenamen und `line-a`, `line-b`, `bus-a`, `gen-a` die stabilen Datenkennungen. Das Grid heißt `Grid A`. UUID-Karten über die vorhandene Mapping-CSV mit diesen Kennungen verknüpfen.
