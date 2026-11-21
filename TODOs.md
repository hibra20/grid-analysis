# TODOs

- [x] **Redispatch hourly energy and price import — resumed by the user on 2026-11-19.** Contract 1 accepts supplied
  MWh and EUR/MWh per generator, scenario and complete UTC hour. Layout 18 stores immutable delivery revisions;
  the standalone map, scenario/hour heatmap and generator table display signed costs. Archives preserve deliveries.
- [ ] **External Redispatch adapters.** Confirm source samples, measure IDs, external asset mappings, settlement
  signs, sub-hour integration and correction/cancellation semantics before implementing source-specific adapters.

Requested/planned/delivered is explicit per delivery. A new complete delivery supersedes the displayed revision;
absent rows stay unknown. REF/OUTAGE active-power differences must not be treated as Redispatch. Future adapters
must use the existing serialized write path and the confirmed source conventions.

Details: [Redispatch open item](docs/REDISPATCH.md) and
[original requirements](output/prompts/datenbank-redispatch-prompt.md).



# weitere ideen:
für die netzkarte gelten andere filter und co...

- [x] nur 380 kV visualisieren, den Rest (z. B. 220 kV) ausblenden: Kartenfilter mit Spannungsebenen,
  Ausblenden/Abblenden ([MAP.md](docs/MAP.md#map-filter-and-scenario-comparison)).
- [x] nur LKx anzeigen und über die Szenarien vergleichen: Figma-Gruppen und Namenssuche (`LK*`) im
  Kartenfilter, darunter „Szenariovergleich der Auswahl“.
- [x] Tabellen im Dashboard filterbar (gemeinsamer Textfilter mit `*`, `?`, mehreren Mustern und `-Ausschluss`).
- [x] LODF aus der festen Ansicht entfernt; nur noch über „Add chart“ (Streudiagramm und Balken je Leitung).
- [x] Graph der Figma-Struktur ([FIGMA-ZUORDNUNG.md](docs/FIGMA-ZUORDNUNG.md#struktur-als-graph)).
- [x] Zellen-Limits gelöscht (MAX_RESULT_ROWS, MAX_RESULT_CELLS, MAX_RUN_CELLS); alle Ergebnisse werden importiert.
- [x] Figma-Struktur vollständig (Leitungen/Werke je Spannungsebene, Grossgeraete, Werke frame, LK1…LK7) in
  [FIGMA-ZUORDNUNG.md](docs/FIGMA-ZUORDNUNG.md); `LK1_2` aus dem Export zählt als `LK1`.
- [x] Dashboard: Scenarios = nur Infos (Ausfälle, Zeitfenster, Rechenstatus, Rechenkontext); Assessment = Urteile,
  Kennzahlen, Ergebnisqualität, Ladeprofil, PowerFactory-Originalbewertung.
- [x] Ergebnisqualität: konvergierte / nicht konvergierte Stunden je Lauf.
- [x] Keine Bewertung in PowerFactory: main.py rechnet und exportiert nur, die Bewertung macht das Dashboard
  (Phase 2 entfernt, kein Speicherproblem bei Jahreslauf × 30.000).
- [x] Rückgängig/Wiederholen (Strg/Cmd+Z) für Kartenfilter, Netz, Spannung, Szenario, Auswahl und Kartenmodus.
- [x] n-1 in den Testdaten (`prepare_network_stress_demo.py --year`: 24 Ausfälle, n-1 und (n-1)' je Fall).
- [x] Drei Seiten: Auswertung (`/`, Filter Netze/Spannungsebenen/Fälle schließen aus der ganzen Bewertung aus), Diagramme (`/charts`, eigene Auswahl je Diagramm, Assets), Netzkarte (`/network`).
- [ ] Verlauf „Network at a time“ (Extremwerte je Stunde) folgt dem Netzausschluss noch nicht; er zeigt das ganze Netz.
- [x] Testdaten 30.000 Betriebsmittel × 1 Jahr (mit n-1): `scripts/prepare_network_stress_demo.py --year`;
  gemessen mit `scripts/benchmark_pages.py` und im Browser, optimiert – alle Bedienaktionen unter 200 ms, Seiten
  0,8–2,0 s beim ersten Aufbau ([PERFORMANCE.md](docs/PERFORMANCE.md)).
- [x] Diagramm-Dialog: Zeitreihen lassen sich direkt im Dialog hinzufügen und werden automatisch ausgewählt.
