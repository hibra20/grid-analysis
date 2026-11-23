# Figma-Netzkarte und PowerFactory-Zuordnung

Eine Leitung oder Station hat zwei unabhängig gepflegte Kennungen. Die **Figma-ID** bezeichnet die gezeichnete Objektgruppe im SVG. Die **element_id** bezeichnet das Betriebsmittel im Katalog der PowerFactory-Ergebnisdatenbank. Das Dashboard verbindet beide über die Tabelle `map_element_links`.

## Welche Figma-Ebene bekommt die ID?

Die Struktur der Figma-Datei (Stand des Fotos `docs/IMG_7396.heic`). Der Frame der Netzkarte enthält vier Arten von
Betriebsmittelgruppen, jeweils mit den Zonen **LK1 … LK7**, sowie Ebenen ohne Betriebsmittel:

```text
Netzkarte-…-SVG (Frame)
├── Leitungen 380 · Leitungen 220 · Leitungen 110 · Leitungen 52     (Gruppe je Spannungsebene)
│   └── LK1 … LK7                                                   (Gruppe · Zone)
│       └── Leitung  name: _UUID                                    ← eine Leitung (Gruppe „single power line“)
│           ├── shadow                                              (Vektor)
│           ├── 380kV / 220kV / 110kV / 52kV                        (Vektor in der Farbe der Spannungsebene)
│           ├── label (optional)                                    (Text; nicht bei 52 kV)
│           └── mastknoten (opt.)                                   (Instanz, spannung=…kV; nicht bei 52 kV)
│               ├── shadow
│               ├── Rectangle
│               └── Text
├── Werke_380 · Werke_220 · Werke_110 · Werke_52                    (Gruppe je Spannungsebene)
│   └── LK1 … LK7
│       ├── substation  name: _UUID                                 ← ein Werk (Instanz)
│       │   ├── shadow
│       │   └── substation-large / substation-small
│       └── divided substation  name: _UUID                         ← ein geteiltes Werk (Instanz)
│           ├── shadow
│           ├── substation-small
│           └── divider
├── Grossgeraete
│   └── LK1 … LK7
│       ├── grossgeraet  name: _UUID                                ← Großgerät (Instanz)
│       │   ├── shadow vectors
│       │   ├── main vectors
│       │   └── Text
│       └── drosselspule doppel  name: _UUID                        ← Doppeldrossel (Instanz)
│           ├── Vector (Strokes)
│           ├── Vector
│           └── Text
├── Werke frame
│   └── LK1 … LK7
│       └── frame  name: _UUID                                      ← Rahmen eines Werks (Instanz)
│           ├── text
│           └── box
│               ├── shadow
│               └── border
├── Grenzen                                                         (keine Betriebsmittel)
├── Legende
├── trafo
└── loose elements
```

### Struktur als Graph

```mermaid
flowchart LR
  frame["Netzkarte-…-SVG<br/>Frame"]

  subgraph L["Leitungen · je Spannungsebene"]
    direction LR
    lcat["Leitungen 380 · 220 · 110 · 52"] --> llk["LK1 … LK7<br/>Zone"] --> line["Leitung<br/><code>_UUID</code>"]
    line --> lshadow["shadow"]
    line --> lkv["380kV / 220kV / 110kV / 52kV<br/>Linie in Spannungsfarbe"]
    line --> llabel["label (optional)"]
    line --> mast["mastknoten (opt.)<br/>spannung=…kV"]
    mast --> m1["shadow · Rectangle · Text"]
  end

  subgraph W["Werke · je Spannungsebene"]
    direction LR
    wcat["Werke_380 · _220 · _110 · _52"] --> wlk["LK1 … LK7"]
    wlk --> sub["substation<br/><code>_UUID</code>"]
    wlk --> div["divided substation<br/><code>_UUID</code>"]
    sub --> s1["shadow · substation-large / -small"]
    div --> d1["shadow · substation-small · divider"]
  end

  subgraph G["Großgeräte"]
    direction LR
    gcat["Grossgeraete"] --> glk["LK1 … LK7"]
    glk --> gg["grossgeraet<br/><code>_UUID</code>"]
    glk --> dr["drosselspule doppel<br/><code>_UUID</code>"]
    gg --> g1["shadow vectors · main vectors · Text"]
    dr --> g2["Vector (Strokes) · Vector · Text"]
  end

  subgraph F["Werksrahmen"]
    direction LR
    fcat["Werke frame"] --> flk["LK1 … LK7"] --> fr["frame<br/><code>_UUID</code>"]
    fr --> f1["text · box (shadow, border)"]
  end

  frame --> lcat
  frame --> wcat
  frame --> gcat
  frame --> fcat
  frame --> rest["Grenzen · Legende · trafo · loose elements"]

  line & sub & div & gg & dr & fr -.-> links["maps/nord.mapping.csv<br/>figma_id → element_id"]
  links --> cat[("Katalog der Analyse<br/>element_id · Name · Netz · kV · Klasse")]
  cat --> values[("Stundenwerte je Szenario")]

  classDef free fill:#eef3f7,stroke:#8aa0b2,color:#1f2d3a;
  classDef id fill:#fdf1dc,stroke:#c98a16,color:#3b2a06,stroke-width:2px;
  classDef part fill:#ffffff,stroke:#c3ccd4,color:#4a5866,stroke-dasharray:3 3;
  classDef none fill:#f6f6f6,stroke:#d0d0d0,color:#7a7a7a;
  classDef data fill:#e5f4ea,stroke:#3d8b5a,color:#163a24;
  class frame,lcat,llk,wcat,wlk,gcat,glk,fcat,flk free;
  class line,sub,div,gg,dr,fr id;
  class lshadow,lkv,llabel,mast,m1,s1,d1,g1,g2,f1 part;
  class rest none;
  class links,cat,values data;
```

| Ebene im Graph | Trägt eine ID? | Rolle im Dashboard |
|---|---|---|
| Frame, Kategorie je Spannungsebene, LK-Zone (blau) | Nur den Gruppennamen, keine UUID | Frei umbenenn- und verschiebbar. Die Netzkarte liest die Namen als **Figma-Gruppen** und bietet sie im **Kartenfilter** an: `LK1` wählt LK1 aller Kategorien, `Leitungen 380` alle 380-kV-Leitungen, `Werke 220` alle 220-kV-Werke. Figma macht wiederholte Namen beim Export eindeutig (`LK1`, `LK1_2` …); das Dashboard führt sie wieder zu `LK1` zusammen. Die Namenssuche durchsucht den Gruppenpfad ebenfalls (`LK*`). |
| Objekt (orange): Leitung, substation, divided substation, grossgeraet, drosselspule doppel, frame | Ja: Ebenenname `_` + UUID | Genau eine Zeile in `map_element_links`; sie verbindet die Zeichnung mit der `element_id` im Katalog. Hover, Klick, Färbung und Szenariovergleich hängen daran. |
| Zeichenbestandteile (gestrichelt): shadow, Spannungsvektor, label, mastknoten, substation-large/-small, divider, Vektoren, Text, box | Nein | Gehören zum Objekt; werden mit ihm gefärbt, ein- und ausgeblendet. Die Spannungsfarbe des Vektors bleibt erhalten. |
| Grenzen, Legende, trafo, loose elements (grau) | Nein | Bleiben unverändert sichtbar und sind nicht anklickbar. Sollen Transformatoren oder lose Elemente Werte zeigen, brauchen sie je eine `_UUID`-Objektebene wie die übrigen Betriebsmittel. |
| Katalog und Stundenwerte (grün) | `element_id` | Kommen aus der Ergebnisdatenbank. Spannungsebene (kV), Netz und Klasse für die übrigen Kartenfilter stammen von hier, nicht aus der Zeichnung. |

- **Kategorie, Spannungsebene und LK** strukturieren die Zeichnung. Du kannst sie umbenennen oder verschieben. Die Zuordnung folgt der Objekt-ID über alle Gruppierungsebenen hinweg.
- **Die Objektgruppe trägt die vollständige ID** einschließlich des führenden Unterstrichs. Im exportierten SVG steht beispielsweise `<g id="_550e8400-e29b-41d4-a716-446655440000">`. Bei Instanzen (substation, grossgeraet, frame …) trägt die Instanz selbst den UUID-Namen, nicht ihre Unterebenen. Eine einzelne Vektorform kann die ID ebenfalls tragen. Gültig sind 32 Hexadezimalzeichen oder die Schreibweise mit Bindestrichen wie im Beispiel. Beim Zuordnen zählt die exakte Schreibweise aus dem SVG.
- **shadow, Spannungsvektor, label, mastknoten und Symbole** gehören zur Objektgruppe. Nutze eigene UUID-Gruppen für Teile, die ein anderes Betriebsmittel auswählen sollen. Ein nur zur Orientierung gezeichneter Mast, die Legende und der Kartenhintergrund brauchen keine Zuordnung.
- **Mehrere Darstellungen einer Leitung** bekommen je eine unterschiedliche Figma-ID. Trage für beide dieselbe `element_id` ein. Das Dashboard zeigt beide Zeichnungen und verwendet einen gemeinsamen Messwert. Doppelte Objekt-UUIDs im SVG meldet es als Fehler.

### Weg der Daten

```mermaid
flowchart LR
  figma["Figma<br/>Objektgruppen mit _UUID"] -->|"SVG-Export<br/>Include id attribute"| svg["maps/nord.svg<br/>im Kartenordner"]
  svg --> match["Abgleich<br/>GET /maps/nord/match"]
  file["maps/nord.mapping.csv<br/>einzige Quelle der Zuordnung"] --> match
  csv["Upload im Dashboard<br/>figma_id, element_id"] -->|"geprüft, zusammengeführt"| file
  catalog[("Katalog der Analyse")] --> match
  match --> map["Netzkarte"]
  hours[("Stundenwerte<br/>GET /maps/nord/values")] --> map
  map --> filter["Kartenfilter<br/>kV · Art · Netz · Figma-Gruppe · Name"]
  filter --> compare["Szenariovergleich<br/>der gefilterten Auswahl"]
```

## Drei unabhängige Ebenen

| Vorhanden | Karte | Interaktion | Messwerte |
|---|---|---|---|
| nur SVG | ja | Zoom, Verschieben, Gesamtnetz, Vollbild | nein |
| SVG + gültige Zuordnung | ja | zugeordnete Betriebsmittel auswählbar | nur wenn QDS-Ergebnisse vorliegen |
| SVG + Zuordnung + QDS | ja | vollständig für zugeordnete Betriebsmittel | ja |
| Zuordnung teilweise | ja | nur zugeordnete Betriebsmittel | nur für zugeordnete |
| Zuordnungsdatei fehlerhaft | ja | keine unsicheren Verknüpfungen | keine falschen Werte |

Eine fehlende Zuordnungsdatei ist kein Fehler. Über der Karte steht der Zustand, etwa „Karte geladen – keine
PowerFactory-Zuordnung vorhanden.“ oder „Karte geladen – 812 von 1.040 Betriebsmitteln zugeordnet.“, darunter
die Herkunft der Zuordnungen und aufklappbar jede abgelehnte Zeile. Nicht zugeordnete Objekte bleiben normal
sichtbar, sind nicht anklickbar und lösen keine Messwertabfrage aus.

## Zuordnungsdatei im Kartenordner

Lege neben `nord.svg` optional `nord.mapping.csv` ab. Das Dashboard erkennt die Datei am Namen, liest sie bei
jedem Laden der Karte neu (**Karten neu laden**, kein Neustart) und verändert die SVG nicht.

```text
maps/
├── nord.svg
├── nord.mapping.csv
├── sued.svg
└── sued.mapping.csv
```

Format: UTF-8 (mit oder ohne BOM), Komma oder Semikolon, Kopfzeile mit `figma_id` und `element_id` in beliebiger
Reihenfolge und Schreibweise; weitere Spalten werden ignoriert. Leere Zeilen werden übersprungen, eine Zeile ohne
`element_id` trifft keine Aussage. Mehrere Figma-Objekte dürfen dieselbe `element_id` nennen.

Jede Zeile wird gegen die SVG und den Betriebsmittelkatalog der gewählten Berechnung geprüft. Nicht übernommen und
gemeldet werden: unbekannte oder in der SVG doppelt vergebene Figma-IDs, unbekannte `element_id`s, zu kurze Zeilen
und Figma-IDs, die in mehreren Zeilen unterschiedliche Ziele haben (keine davon gilt). Wiederholte Zeilen mit
gleichem Ziel gelten einmal und werden gemeldet. Ist die Datei insgesamt unlesbar (falsche Kopfzeile, kein UTF-8,
defektes CSV), wird sie ganz ignoriert. Ohne geöffnete Berechnung lässt sich nichts prüfen; dann gilt keine
Zuordnung. Es wird nie geraten.

**Welche Zuordnung gilt:** ausschließlich die gültigen Zeilen von `<karte>.mapping.csv` (Festlegung vom
22.11.2026). Ohne diese Datei ist kein Objekt anklickbar und es werden keine Messwerte abgefragt, auch nicht bei
älteren Karten, deren Ebenennamen PowerFactory-Namen sind, und auch nicht für Zuordnungen, die frühere Versionen des
Dashboards in der Datenbank (`map_element_links`) gespeichert haben. Beides erscheint nur noch als Vorschlag in der
CSV-Vorlage; wirksam wird es erst, wenn die Vorlage geprüft und als `<karte>.mapping.csv` gespeichert ist. Ist die
Datei unlesbar, gilt keine Zuordnung, bis sie korrigiert ist.

## Zuordnung im Dashboard anlegen

1. Exportiere den gesamten Kartenframe aus Figma als SVG mit **Include “id” attribute**. Lege etwa `nord.svg` im aktiven Kartenordner ab. Den Ordner findest du unter **Netzkarte → Karten hinzufügen / Speicherort**.
2. Wähle die gewünschte Analyse und Karte. Klicke nach einem neuen Export auf **Karten neu laden**. Bei einer UUID-Karte erscheint unter **Karten hinzufügen / Speicherort → Figma-Zuordnung** die CSV-Vorlage.
3. Lade **Zuordnung als CSV (Vorlage)** und **Betriebsmittelkatalog**. Die Vorlage enthält alle Objekt-IDs deiner Zeichnung, die geltenden Zuordnungen und, zum Prüfen, Vorschläge aus früheren Importen sowie aus Ebenennamen, die genau ein Betriebsmittel benennen. Im Katalog findest du die `element_id` zusammen mit Name, Netz, Klasse und PowerFactory-Pfad. Nutze Netz und Pfad zur Unterscheidung gleichnamiger Leitungen.
4. Kopiere die passende `element_id` in die Zeile der Figma-ID. Beispiel mit einer fiktiven Katalog-ID:

   ```csv
   figma_id,element_id
   _550e8400-e29b-41d4-a716-446655440000,2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881
   ```

5. Lege die Datei als `<karte>.mapping.csv` in den Kartenordner, oder wähle sie unter **CSV prüfen und in `<karte>.mapping.csv` übernehmen** (nur im lokalen Betrieb). Der Upload wird vollständig geprüft und dann in die Datei übernommen: Eine belegte Zeile setzt oder korrigiert genau eine Zuordnung, leere Zielfelder und ausgelassene Zeilen behalten den Stand der Datei. Bei jedem Fehler (unbekannte Figma-ID, unbekannte Ziel-ID der gewählten Analyse, doppelte oder widersprüchliche Quell-ID, zu kurze Zeile) verwirft das Dashboard den gesamten Upload. Eine vorhandene Datei mit Fehlern wird nie überschrieben; die Datei wird atomar ersetzt.
6. Prüfe im Zuordnungsbericht die offenen Ebenen. Klicke anschließend die Leitung in der Karte an und vergleiche Namen, Netz und Stundenwert im Inspektor. Die CSV-Vorlage lässt sich jederzeit erneut mit den geltenden Zuordnungen herunterladen.

## Was bleibt bei Änderungen erhalten?

| Änderung | Wirkung |
|---|---|
| Neue Stunde, neues Szenario oder neue Analyse in derselben Datenbank | Dieselbe Zuordnung gilt, sobald die Ziel-ID im Katalog der gewählten Analyse vorkommt. |
| Neuer SVG-Export mit gleichem Dateinamen und gleicher Objekt-ID | Die Zuordnung bleibt erhalten, auch bei geänderter Geometrie, Beschriftung oder LK-Gruppe. |
| Umbenennung von `nord.svg` in `sued.svg` | Der Dateiname ohne `.svg` ist die Kartenkennung. `nord.mapping.csv` ebenfalls in `sued.mapping.csv` umbenennen. |
| Objekt in Figma mit neuer UUID angelegt | Die neue UUID erscheint als offene Zeile in der Vorlage. |
| Projekt oder Objekt in PowerFactory umbenannt bzw. verschoben | Der aktuelle Export berechnet die interne `element_id` aus Projekt- und Objektpfad. Bei geändertem Schlüssel die neue Katalog-ID zuordnen. Eine native PowerFactory-GUID oder CGMES-mRID wird dabei nicht vorausgesetzt. |
| Analyse als Archiv übertragen | SVG und `<karte>.mapping.csv` separat mit denselben Namen in den Kartenordner am Ziel legen. |

Bei älteren Zeichnungen mit Ebenen unter `Elements` und `Generators` ist der Ebenenname die `figma_id` der CSV. Die Tabelle `map_element_links` früherer Versionen bleibt unverändert in der Datenbank und dient nur noch als Vorschlagsquelle der Vorlage.
