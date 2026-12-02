# Custom Charts

Stand: 28.11.2026. Die lokale Diagrammbibliothek enthält 23 Vorlagen in fünf Kategorien. Varianten teilen sich eine Vorlage und denselben Berechnungsweg.

| Kategorie | Vorlagen und Varianten |
|---|---|
| Zeitliche Analyse | Zeitreihe mit Rohwerten, Überlagerung, Aggregation, gleitendem Mittelwert, Grenzlinien und Spannungsband; Fan Chart; Calendar Heatmap; Timeline; Episoden; Threshold Exceedance |
| Statistische Verteilungen | Histogramm absolut/relativ; Dauerlinie/kumulative Überschreitung/Kostendauerlinie; Violin/Boxplot/kombiniert; Ridgeline; Rampenhistogramm |
| Statistische Zusammenhänge | Scatterplot/Farbmessgröße/Hexbin; Korrelationsmatrix; Quadranten-Plot mit Dichtemodus |
| Netztechnische Bewertung | Auslastung absolut/Bereich/Maximum/zeitgleiches Δ/Verschärfung/Entlastung/Reserve; Spannung/Band/Extrema/zeitgleiches Δ/Verletzung/Reserve; LODF-Balken/Zusammenhang; n-1 Before/After; Sankey; Kontingenzmatrix; Pareto |
| Wirtschaftliche Bewertung | Waterfall; dieselbe Kostendauerlinie; Pareto Frontier; derselbe Pareto für Kosten/Energie |

## Bedienung und Wiederherstellung

Die globalen Filter begrenzen die Auswertung. Lokale Plot-Filter bilden eine weitere Schnittmenge; sie erweitern den globalen Umfang nicht. Die Szenario- und Betriebsmittelauswahl ist je Karte gespeichert. Eine ausgewählte leere Betriebsmittelmenge löst keine automatische Auswertung aller Elemente aus. Auslastungsänderungen verlangen ausdrücklich ausgewählte Betriebsmittel.

Über den Griff werden Karten verschoben; Alt + Pfeil nach oben/unten bietet dieselbe Reihenfolgeänderung mit der Tastatur. Die rechte untere Ecke skaliert die Karte. Breite und Höhe können zusätzlich numerisch eingestellt werden. Reihenfolge, Maße, Quellen und Darstellungsoptionen werden mit der Ansicht lokal wiederhergestellt.

Die Einstellungen sind auf bestehenden Karten standardmäßig eingeklappt. Das Info-Symbol öffnet eine modale Erklärung mit Beispielen. Beim Violin Plot lässt sich eine synthetische Grenzlinie verändern; KDE-Anteil und exakte Beispielstunden werden getrennt ausgewiesen. Die Beispiele verwenden keine Ergebnisabfragen. Boxplot-, Kosten-, kumulative und Dichtemodi erhalten eigene Erläuterungen.

Kalendertage und Ereignisse übernehmen ihren UTC-Zeitraum für weitere Analysen. Zeilen mit einem eindeutig zugeordneten Betriebsmittel verlinken zur Netzkarte. Kontingenz, Szenario und Betriebsmittel einer Matrixzelle bleiben in der Auswahl erhalten. Tabellen bieten eine zusätzliche Auswahlmöglichkeit für Verteilungen, Ereignisse, Matrizen und Frontier. Die eigenständige Analyse-Untersektion „Netzzustand“ entfällt; die separate Netzkarte bleibt verfügbar.

Alte Vorlagen werden in `chartMigration.ts` überführt. Kennung, Quellen, Filter und ursprüngliche Konfiguration bleiben erhalten. Anomaly Score führt zur unveränderten Zeitreihe, 3D-Korrelation zum zweidimensionalen Scatterplot mit Farbmessgröße. Die frühere Überlastungsdauer wird als Kalender weitergeführt. Unbekannte künftige Vorlagen werden beim Laden nicht gelöscht. Frühere Boxplot-Zeitgruppierungen bleiben kompatibel.

## Datenvertrag und Methodik

`POST /api/simulation/custom-charts` akzeptiert ausschließlich das validierte `ChartQuery`-Schema. `GET /api/simulation/custom-charts/catalog` liefert den suchbaren Betriebsmittelkatalog seitenweise; Typ-, Grid- und Spannungsebenenfilter greifen vor der Seiteneinteilung.

Die analytischen Ansichten lesen vollständige lokale Parquet-Ergebnisse. Bei älteren Datenbanken werden SQLite-Werte blockweise in temporäre DuckDB-Tabellen übertragen. Die Metadaten und der Ergebnistakt erzeugen erwartete Messzellen; sowohl explizite NULL-Werte als auch vollständig fehlende Zellen bleiben unbekannt. Eine reale gemessene Null bleibt gültig.

- Werte gelten linksseitig konstant für ihr aufgezeichnetes Studienintervall. Intervalle werden am Folgezeitpunkt, am nativen Taktschritt und an den gewählten Zeitgrenzen abgeschnitten. Ohne native Intervallangabe wird der kürzeste positive aufgezeichnete Schritt verwendet und als Annahme ausgewiesen. Nicht aufgezeichnete längere Lücken werden nicht zu zusätzlichen Betriebsstunden.
- Histogramme, gewichtete inverse empirische Quantile und Überschreitungsstunden verwenden alle gültigen Werte. `H(q)` summiert ausschließlich Intervalle mit `Wert > q`. Werte auf der Grenze gehören nicht zur Verletzung.
- Zeitaggregation teilt Intervalle an den Aggregationsgrenzen. Mittelwerte sind zeitgewichtet. Bereits integrierte additive Größen können anteilig summiert werden; Summen von Spannung, Leistung oder Prozentwerten werden abgelehnt. Gleitende Mittelwerte integrieren das tatsächlich überdeckte Zeitfenster. Fehlende aktuelle Werte bleiben auch dort eine Lücke.
- Kalender und Profile teilen Intervalle an UTC-Stundengrenzen. Tages-, Wochen- und Jahresprofile bilden Quantile je Profilintervall; ihre Bänder sind keine Vorhersage und kein einzelner tatsächlicher Tagesverlauf.
- Die KDE-Kontur verwendet maximal 512 gewichtete Werteklassen und 129 Stützstellen einschließlich der geglätteten Ausläufer. Sie ist eine Schätzung. Quartile, Grenzen, Whisker, Ausreißerzahl und Verletzungsstunden werden vor dieser Reduktion aus vollständigen Werten berechnet. Gleiche Fläche, gleiche Spitzenbreite und Gewichtung nach gültiger Dauer sind unterschiedliche Normalisierungen.
- Episoden enden an Zeitlücken, fehlenden Werten, Grenzrückkehr und einem Wechsel zwischen Unter- und Überspannung. Rampen verwenden tatsächliche Zeitabstände und nur zusammenhängende gültige Intervalle. Auslastungsrampen tragen die Einheit pp/h.
- Korrelation paart identische Zeitstempel und gewichtet deren gemeinsame Intervalle. Pearson ist eine gewichtete lineare Korrelation; Spearman verwendet gewichtete mittlere Ränge; Kendall ist tau-b mit Paarproduktgewichten und Bindungskorrektur. Konstante Größen haben keinen definierten Koeffizienten. Regression und Koeffizienten werden vor einer Punktreduktion berechnet. Hexbin verwendet die nächstgelegene Zelle eines normalisierten hexagonalen Gitters.
- Änderungen gegenüber REF verwenden dasselbe Betriebsmittel am selben Zeitpunkt. Ein gemeinsam genutzter explizit ausgewählter REF-Lauf zählt nicht mehrfach als unabhängige Messreihe. Absolute technische Verletzung und relative Entlastung sind getrennte Befunde.
- Kontingenzen verwenden die nativen aufgezeichneten Zellen und die gültigen Betriebsgrenzen. Δ vergleicht dieselbe Kontingenz und denselben Zeitpunkt zwischen n-1 und n-1′. Nicht gespeicherte Sparse-Zellen bleiben unbekannt. Eine gesicherte Verletzung bleibt auch bei weiteren fehlenden Zellen ein technischer Befund. Dauer und Intensität ohne bekannte Intervalle werden nicht erfunden.

Kalenderstunden, Betriebsmittelstunden, Beobachtungszahlen, gewichtete Studienzeitstunden und physikalische Energie sind unterschiedliche Bezugsgrößen. Auslastungsintensität ist pp·h; Spannung wird je Einheit getrennt ausgewertet. Für die gemeinsame Frontier wird bekannte kV-Verletzung über die nominale kV-Spannung in p.u. umgerechnet. Fehlende nominale Spannung verhindert einen vollständigen Vergleich.

## Generatoren und weitere Betriebsmittel (02.12.2026)

Der Betriebsmittelkatalog und der Typfilter kennen Leitungen, Transformatoren, Sammelschienen, Generatoren (ElmSym, ElmGenstat, ElmPvsys), Lasten (ElmLod*) und externe Netze (ElmXnet). Die „Szenario-Zeitreihen“ bieten neben Auslastung und Spannung auch Wirkleistung, Blindleistung, Strom und Scheinleistung an, sofern sie aufgezeichnet sind; für Generatoren, Lasten und externe Netze gibt es dort den passenden Typfilter. Die Messgröße „Redispatch-Kosten“ bzw. „-Energie“ zeigt die stündlichen Liefermengen je Kraftwerk und Szenario samt REF-Gegenstück als Zeitreihe. Fehlende Lieferstunden bleiben Lücken, nicht Null. Ohne ausdrückliche Auswahl werden die Kraftwerke mit der größten Betragssumme gezeigt (Top N). Zusätzlich sind für jeden Generator mit Lieferung die Messgrößen „Redispatch energy“ (MWh), „Redispatch price“ (EUR/MWh) und „Redispatch cost“ (EUR) als Signale wählbar, neben P, Q und I. Sie gelten in allen signalbasierten Diagrammen (Zeitreihe, Histogramm, Scatterplot, Dauerlinie …): ein Szenario-Lauf zeigt die Lieferung seines Szenarios, ein REF-Lauf die eigene Referenzlieferung; fehlende Stunden bleiben Lücken, kein Wert ist Null. Alle Redispatch-Diagramme (Waterfall, Kostendauerlinie, Pareto, Kalender und diese Zeitreihe) lesen ausschließlich Generatoren und blenden den Typfilter entsprechend fest ein.

## Redispatch und Dominanz

Kosten und Energiemengen stammen ausschließlich aus expliziten Redispatch-Lieferungen. Referenz und Planung müssen Kraftwerk und Intervall exakt gemeinsam haben. Fehlende Gegenwerte werden weder als Nullkosten noch als Einsparung interpretiert. Zeitfilter schneiden integrierte Liefermengen anteilig ab.

Der Waterfall beginnt mit den Kosten des gepaarten REF-Umfangs und endet mit den Kosten desselben Planungsumfangs. Die interne Dezimalrechnung stimmt alle Beiträge ab; `exact` enthält die exakten Beitragswerte zusätzlich zu den Plotzahlen. Unvollständiger Vergleichsumfang wird gekennzeichnet. Kosten-Pareto trennt Mehrkosten und Einsparungen je Lieferintervall vor der Gruppenbildung. Energie-Pareto verwendet ausdrücklich absolute Liefermengen.

Die Kostendauerlinie enthält nur vollständige Kraftwerksstunden, gewichtet angeschnittene Intervalle und behält negative Kosten. Die optionale Interpretation ihrer Kostenkonzentration wird vor der grafischen Reduktion berechnet.

Die Frontier verwendet mindestens zwei unterschiedliche auswählbare Kriterien: Kosten, Auslastungsintensität, Spannungsverletzungsintensität und kritische Studienzeitpunkte. Dominanz setzt vollständige gewählte Kriterien und denselben aufgezeichneten technischen Betriebsmittel-/Zeitumfang voraus. Technische Zulässigkeit wird unabhängig davon bestimmt: Eine bekannte Verletzung ist unzulässig, fehlende technische Abdeckung bleibt unbekannt. Preisvorteile kompensieren keine Verletzung.

## Ressourcen und Prüfungen

Karten starten ihre analytische Abfrage erst in der Nähe des sichtbaren Bereichs. Schnelle Filteränderungen werden entprellt; alte Antworten ersetzen keine aktuellen Ergebnisse. Der Frontend-Cache und ein revisionsabhängiger Backend-Cache verwenden berechnete Antworten erneut. Der Backend-Cache ist auf 48 Einträge, zehn Minuten und 64 MiB begrenzt. Höchstens zwei analytische Berechnungen laufen gleichzeitig; jede DuckDB-Verbindung verwendet zwei Threads, 512 MiB Arbeitsspeicher und ein privates temporäres Spill-Verzeichnis.

Zeitreihen behalten je Gruppe grafische Extremwerte, Randpunkte und Lückenmarker in begrenzten Zeitklassen. Scatterplots reduzieren ausschließlich die Darstellung auf maximal 5.000 Punkte. Verteilungsgruppen, Matrixachsen und Ereignisse haben angezeigte Darstellungsgrenzen; Vollstatistik und Gesamtzahlen werden vorher ermittelt. Wirtschaftliche Daten werden beim Berechnen reiner Kostenplots ohne unnötige technische Ergebnisabfrage gelesen. Der vorhandene zusätzliche Rohzeitreihen-Überblick lädt nur, wenn er eingeblendet wurde.

`backend/tests/test_chart_analysis.py` prüft unter anderem gewichtete Quantile, KDE-Masse, fehlende Messzellen, Zeitfilter, Intervallteilung, gleitende Fenster, Episoden, Rampen, zeitgleiche Vergleiche, Hexbin-Gesamtgewicht, gemeinsame REF-Läufe, native Spannungsgrenzen, exakte Kostenabstimmung, unbekannte Frontier-Kriterien und Filter vor Katalog-Paginierung. Ein vollständiges synthetisches Jahr mit 8.760 Zeitschritten prüft Parquet-Auswertung und grafische Reduktion. Frontend-Tests prüfen Kategorien, Migration und datenabhängige Interpretationen.

Die Nachweise verwenden synthetische Daten. Die fachliche Freigabe anhand realer PowerFactory-Studien und eine gesonderte Lastmessung mit sehr großen nativen Jahressweeps bleiben projektbezogene Abnahmeaufgaben.

Browserprüfung am 28.11.2026: Alle 23 Vorlagen mit isolierter synthetischer Studie sichtbar geladen; keine gemeldeten Laufzeitfehler oder externen Anfragen. Violin-/Boxplot- und Hexbin-Moduswechsel, interaktive Erklärung ohne Ergebnisabfrage, Hell-/Dunkeldarstellung, Tastaturverschiebung, Wiederherstellung von 700 × 820 px sowie die Anpassung an 390 px Bildschirmbreite geprüft. Kosten ohne Lieferung blieben ausdrücklich unbekannt; die Kostenrechnung selbst ist mit expliziten synthetischen CSV-Lieferungen in den Backend-Tests abgedeckt.

## Anordnung und Größe (28.11.2026)

Hinzugefügte Diagramme nutzen die volle Breite und wachsen mit ihrem Inhalt; innerhalb einer Karte wird nicht
gescrollt. Die Zeichenfläche ist standardmäßig 560 px hoch und lässt sich über die Leiste unter der Karte zwischen
280 und 2000 px ändern (auch mit Pfeil hoch/runter). Matrix, Ridgeline und Zeitleiste werden höher, bis jede Zeile
lesbar ist. Die Breite wird an der unteren rechten Ecke verkleinert, schmale Karten stehen nebeneinander;
„Volle Breite“ stellt sie zurück. Verschoben wird an der Titelleiste oder mit den Pfeiltasten. Darstellungs-, Filter-
und Quellsignaleinstellungen sind eingeklappt. Die Erklärung der Bestandteile steht schon im Dialog „Add chart“.
Die Seite hat keinen globalen Grid- und Spannungsfilter; je Diagramm ist er optional. Die oben genannte
Browserprüfung mit 700 × 820 px beschreibt den früheren Stand.

