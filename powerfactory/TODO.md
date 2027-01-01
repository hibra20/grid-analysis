# Offene Punkte zur Kopplung mit GridLensAssessment

Stand 31.12.2026. Die Angleichung ist erledigt: Das Dashboard rechnet mit einer unveränderten Kopie des Packages
`outage_assessment`. Regeln und Ablauf stehen in [SOURCE.md](SOURCE.md).

## In PowerFactory zu prüfen

Alles Folgende ist nur mit Ersatzobjekten getestet.

- [ ] `start_assessment.py` in PowerFactory 2026 SP3: Case-Manager, REF, ein Fall mit n-1 und (n-1)′, Import, Browser.
- [ ] Aus GridLensAssessment heraus: in Schritt 3 „Export to dashboard“ wählen, unter „Folder of the dashboard“ dieses Repository (leer, wenn es daneben
      liegt); einmal mit leerem Feld „Database“, einmal mit einer eigenen Datei, zweimal nacheinander.
- [ ] n-1-Zahlen eines Falls gegen den HTML- oder PDF-Bericht halten: Überlastungen, höchste Auslastung, nicht konvergierte
      Ausfälle.
- [ ] P, Q und I: Sind die Werte in der Datenbank, und wie viel länger dauert die QDS dadurch?
- [ ] Einen Lauf mittendrin abbrechen (PowerFactory beenden) und neu starten: Werden die Einstellungen zurückgesetzt?
- [ ] Speicherbedarf beim Import eines großen n-1-Ergebnisses. Beide Seiten eines Falls liegen gleichzeitig im Speicher.

## Bewertungsregeln

Seit 31.12.2026 bewertet das Dashboard wie das Package. `backend/tests/test_assessment_equality.py` und
`backend/tests/test_sweep_changes.py` vergleichen beide auf zufälligen Werten.

- Verschlechtert: um mehr als 0,1 %-Punkte bzw. 0,001 p.u. gegenüber REF zur selben Zeit.
- Neu: über der Grenze zu einem Zeitpunkt, zu dem REF sie einhält. Verletzt REF die Grenze zu einer anderen Zeit, heißt
  es „verschlechtert“.
- Knoten unter 0,1 p.u. sind spannungslos: ein eigener Befund, keine Unterspannung.
- Kleine Spannungsreserve: weniger als 0,01 p.u. Abstand zum Band.
- Abgeschaltete Betriebsmittel: nicht bewertet, solange ihr eigener Ausfall läuft; während der übrigen Ausfälle des Falls schon.
- (n-1)′ gegen n-1: je Ausfall und Zeitpunkt, in der Netzzustandsmatrix.

Was noch abweicht:

- [ ] Das Package bewertet auch Zeitschritte außerhalb der Ausfallfenster, wenn der Fall dort von REF abweicht. Das
      Dashboard bewertet nur die Fenster; bleibt ein Ausfall nach seinem Ende bestehen, meldet es das als Hinweis.
- [ ] Ein Zweig ohne Auslastungswert heißt im Package „abgetrennt“. Im Dashboard ist es ein fehlender Wert, der Lauf gilt
      als unvollständig.
- [ ] Toleranzen, die jemand im Package ändert, übernimmt das Dashboard nicht. Es nutzt die Werte aus seinem Dialog
      „Limits“ und die Vorgaben oben.
- [ ] Verteilungen (Distributions) lassen ein abgeschaltetes Betriebsmittel für den ganzen Fall weg, auch wenn es während eines
      anderen Ausfalls in Betrieb ist.
