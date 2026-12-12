import { useId, useRef, useState } from 'react';
import type { ChartKind } from './chartTemplates';

type Explanation = { purpose: string; parts: [string,string][]; examples: [string,string][]; limits: string };
const INFO: Partial<Record<ChartKind, Explanation>> = {
  boxplot: { purpose: 'Eine gewichtete Verteilung zeigt, in welchen Wertebereichen das Netz häufig und selten betrieben wird. Violine und Boxplot beschreiben dieselben gültigen Ergebniswerte aus unterschiedlichen Blickwinkeln.',
    parts: [['Dichtekontur','Die horizontale Breite ist eine geschätzte Dichte. Die vertikale Ausdehnung ist die Streuung der Werte. Eine einzelne Breite ist keine Stundenanzahl.'],
      ['Box, Q1, Median, Q3','Quartile teilen die zeitgewichtete Verteilung näherungsweise in vier gleich große Zeitanteile. Die Box reicht von Q1 bis Q3; der Interquartilsabstand ist Q3 − Q1.'],
      ['Minimum und Maximum','Die äußersten tatsächlich beobachteten gültigen Werte. Eine geglättete Kontur kann darüber hinausreichen.'],
      ['Whisker und Ausreißer','Whisker reichen zu den äußersten Beobachtungen innerhalb 1,5 IQR. Punkte außerhalb sind statistische Ausreißer, keine automatische technische Störung.'],
      ['Grenzwert und Fläche','Bei normierter zeitgewichteter Dichte entspricht eine Fläche näherungsweise einem relativen Zeitanteil. Multipliziert mit der gültigen Dauer ergibt sie geschätzte Betriebsstunden. Die exakten Überschreitungsstunden werden direkt aus den vollständigen Werten berechnet.'],
      ['Glättung und Normalisierung','Starke Glättung kann mehrere Betriebsregime verdecken; schwache Glättung kann Einzelspitzen überbetonen. Gleiche Spitzenbreite ist für Formenvergleiche geeignet, aber nicht für den direkten Vergleich von Dichtehöhen.']],
    examples: [['narrow','Schmal: Die Werte konzentrieren sich auf einen engen Betriebsbereich.'],['wide','Breit: Unterschiedliche Belastungszustände erzeugen eine große Streuung.'],['bimodal','Zwei Gipfel: Ein Hinweis auf unterschiedliche Regime; keine Erklärung ihrer physikalischen Ursache.'],['upperTail','Langer oberer Ausläufer: Seltene hohe Werte können technisch entscheidend sein.'],['lowerTail','Langer unterer Ausläufer: Seltene niedrige Werte können beispielsweise Unterspannungen enthalten.'],['violation','Grenzüberschreitung: Hervorgehobene Dichtefläche oberhalb der Grenze.']],
    limits: 'Die Violine enthält keine zeitliche Reihenfolge. Seltene kurze Extrema sind auch dann relevant, wenn ihre Fläche klein ist. Eine Form allein weist weder eine Freischaltung noch eine Ursache nach. Die Kontur ist eine KDE-Schätzung; Quartile, Min/Max und Überschreitungsdauer stammen aus vollständigen Daten.' },
  histogram: { purpose: 'Ein Histogramm verteilt die gültige Dauer auf gemeinsame Werteklassen. Es zeigt typische Betriebsbereiche und die Häufigkeit hoher oder niedriger Werte.',
    parts: [['X-Achse','Werteintervalle in der Einheit der Messgröße; alle verglichenen Verteilungen verwenden dieselben Klassen.'],['Balkenhöhe','Zeitgewichtete Dauer innerhalb der Klasse. Bei mehreren Betriebsmitteln sind dies Betriebsmittelstunden, keine Kalenderstunden.'],['Relative Häufigkeit','Dauer einer Klasse geteilt durch die gesamte gültige Dauer. Fehlende Ergebnisse gehören nicht zum Nenner.'],['Klassenbreite','Große Klassen glätten Details, kleine Klassen zeigen feinere Strukturen. Fachliche Grenzwerte sollten nicht durch ungünstige Klassen verdeckt werden.']],
    examples: [['narrow','Enger Betriebsbereich.'],['wide','Breit verteilte Betriebszustände.'],['bimodal','Mehrere häufige Wertebereiche.'],['bins','Andere Klassenbreite: dieselben Daten können optisch anders wirken.']],
    limits: 'Beobachtungsanzahl und Betriebsstunden stimmen nur bei gleich langen Intervallen überein. Es wird keine zeitliche Reihenfolge dargestellt. Die Randklasse enthält den maximalen Wert.' },
  durationCurve: { purpose: 'Die Dauerlinie sortiert Werte nach ihrer Höhe. Die kumulative Variante beantwortet für jeden Schwellenwert exakt, wie lange der Wert überschritten wurde.',
    parts: [['Dauerlinie','X ist der Anteil der gültigen Dauer, Y die Messgröße. Hohe Werte links stehen für seltene Spitzen.'],['Kumulative Überschreitung','X ist der Schwellenwert q, Y die Summe aller gültigen Intervalle mit Wert > q. Werte genau auf q zählen nicht als Überschreitung.'],['Intensität','Die Fläche der Überschreitungsdauer oberhalb eines konstanten Grenzwerts entspricht der linearen Verletzungsintensität, etwa pp·h.'],['Cost Duration Curve','Explizit gelieferte vollständige Redispatch-Stunden werden nach EUR/h sortiert. Negative Kosten bleiben als negative Werte erkennbar.']],
    examples: [['steep','Steiler Abfall: hohe Werte treten überwiegend kurz auf.'],['flat','Flacher Abschnitt: ein ähnlicher Betriebszustand besteht lange.'],['violation','Fläche jenseits einer Grenze: Häufigkeit und Intensität sind unterschiedliche Größen.']],
    limits: 'Die Sortierung entfernt die zeitliche Reihenfolge. Zwei unabhängig sortierte Kurven dürfen nicht voneinander subtrahiert werden, um einen zeitgleichen Freischaltungseffekt abzuleiten. Fehlende Kosten sind keine Nullkosten.' },
  fan: { purpose: 'Statistische Tages-, Wochen- oder Jahresprofile zeigen typische Verläufe und ihre Streuung über wiederholte vergleichbare Zeitintervalle.',
    parts: [['Median','Die mittlere Linie trennt die gewichtete Verteilung pro Profilintervall in zwei Hälften.'],['Quartilband','Q1 bis Q3 umfasst näherungsweise die mittleren 50 % der gültigen Dauer.'],['Perzentilbänder','Zum Beispiel P5 bis P95 beschreibt die mittleren 90 %. Die Bandgrenzen werden unabhängig für jedes Profilintervall berechnet.'],['Minimum und Maximum','Zeigen beobachtete Extremwerte; eine große Hüllkurve kann durch wenige Ereignisse entstehen.']],
    examples: [['narrow','Schmales Band: ähnlicher Betrieb an vielen Tagen.'],['wide','Breites Band: hohe Variabilität oder wechselnde Regime.'],['fan','Typische Lastspitze mit unterschiedlich ausgeprägten Tagesextremen.']],
    limits: 'Alle Profile verwenden UTC. Das Profil ist keine Vorhersage und kein tatsächlich durchlaufener Tag. Perzentile verschiedener Intervalle gehören nicht zwingend zum selben Ereignis. Fehlende Zeiten werden nicht als Null ergänzt.' },
  correlationScatter: { purpose: 'Zeitgleich gepaarte Messwerte zeigen statistische Zusammenhänge. Hexbin fasst bei großen Datenmengen die Dauer in sechseckigen Klassen zusammen.',
    parts: [['Scatterplot','Jeder Punkt ist ein gültiges Wertepaar am selben Zeitpunkt. Die dritte Messgröße kann die Farbe bestimmen.'],['Hexbin','Die Lage beschreibt zwei Wertebereiche; die Farbe beschreibt ihre aufsummierte gültige Dauer. Ein dichter Bereich ist ein häufiger Betriebszustand.'],['Pearson','Misst lineare Zusammenhänge. Ein gekrümmter Zusammenhang kann einen kleinen Pearson-Wert besitzen.'],['Spearman und Kendall','Bewerten die Rangordnung beziehungsweise übereinstimmende und gegensinnige Paarordnungen. Zeitgewichte und Bindungen werden berücksichtigt.'],['Regression','Eine gewichtete Ausgleichsgerade beschreibt den linearen Trend. Sie ist kein physikalisches Modell und kein Nachweis einer Ursache.']],
    examples: [['positive','Positive Korrelation: beide Größen steigen häufig gemeinsam.'],['negative','Negative Korrelation: eine Größe steigt, während die andere fällt.'],['cloud','Kein klarer linearer Zusammenhang.'],['curve','Nichtlinearer Zusammenhang: ein einzelner Koeffizient reicht zur Erklärung nicht aus.'],['hexbin','Dichtebereiche machen häufige Zustände trotz vieler Punkte sichtbar.']],
    limits: 'Korrelation ist keine Kausalität. Unpassende Zeitraster, fehlende Paarwerte und unterschiedliche Modelle schränken die Vergleichbarkeit ein. Konstante Größen haben keinen definierten Korrelationskoeffizienten. Grafisch reduzierte Punkte beeinflussen den Koeffizienten nicht.' },
  correlationMatrix: { purpose: 'Die Matrix zeigt dieselbe Korrelationsanalyse für alle gewählten Messgrößenpaare eines Betriebsmittels.',
    parts: [['Zelle','Farbe und Zahl sind ein Korrelationskoeffizient zwischen −1 und +1.'],['Diagonale','Selbstkorrelation ist bei variablen Messgrößen +1. Bei konstanten oder fehlenden Daten bleibt sie unbekannt.'],['Paarabdeckung','Jedes Messgrößenpaar kann eine andere gültige Vergleichsdauer besitzen.']],
    examples: [['positive','Positive und negative Beziehungen getrennt lesen.'],['matrix','Leere Zellen sind fehlende oder nicht auswertbare Paare.']],
    limits: 'Eine hohe Korrelation macht zwei Messgrößen nicht physikalisch austauschbar. Gemeinsame Tagesgänge können starke Beziehungen erzeugen, ohne dass ein direkter Ursache-Wirkungs-Zusammenhang vorliegt.' },
  quadrant: { purpose: 'REF und Planung werden für identische Betriebsmittel und Zeitpunkte gegeneinander gestellt. Absolute Grenzverletzung und relative Veränderung bleiben getrennte Aussagen.',
    parts: [['Gleichheitsdiagonale','Auf y = x ist der Wert unverändert. Oberhalb ist der Planungswert höher, unterhalb niedriger.'],['Betriebliche Grenzen','Horizontale und vertikale Grenzlinien unterscheiden neue, fortbestehende und behobene Verletzungen.'],['Verschärfung / Entlastung','Eine Entlastung von 125 auf 105 % bleibt absolut eine Grenzwertverletzung.'],['Dichteansicht','Fasst zeitgleich gültige Paare in Klassen zusammen; die technische Einstufung basiert weiterhin auf allen Paaren.']],
    examples: [['quadrant','Oben links: neu verletzt; oben rechts: fortbestehend; unten rechts: behoben.'],['negative','Niedrigere Planungswerte können Entlastung zeigen; bei Spannung müssen untere und obere Grenzen betrachtet werden.']],
    limits: 'Unterschiedliche Zeiten oder Betriebsmittel dürfen nicht gepaart werden. Ohne REF-Wert ist die relative Änderung unbekannt. Die Differenz unabhängiger Maxima ist keine zeitgleiche Änderung.' },
  episodes: { purpose: 'Episoden sind zeitlich zusammenhängende Grenzwertverletzungen. Dauer, maximale Höhe und integrierte Intensität beschreiben unterschiedliche Aspekte eines Ereignisses.',
    parts: [['X-Achse','Dauer einer Episode in Stunden.'],['Y-Achse','Größte Grenzwertverletzung der Episode.'],['Fläche / Farbe','Die Intensität integriert die Verletzung über gültige Zeitintervalle. Einheit z. B. pp·h, keine Energie.'],['Beginn und Ende','Die Tabelle und der Drill-down führen zum tatsächlichen Zeitraum. Fehlende Werte und Zeitlücken unterbrechen Episoden.']],
    examples: [['episodes','Kurze intensive und lange schwächere Episoden können eine ähnliche Intensität besitzen.'],['flat','Lange geringe Überschreitungen unterscheiden sich betrieblich von kurzen Spitzen.']],
    limits: 'Lineare Verletzungsintensität ist kein thermisches Alterungs- oder Schadensmodell. Eine Datenlücke beweist weder das Ende noch die Fortsetzung einer physischen Verletzung; sie beendet die gesichert zusammenhängende Episode.' },
  ridgeline: { purpose: 'Gestaffelte Dichtekurven vergleichen die Form mehrerer gewichteter Verteilungen, etwa Monate oder Szenarien.',
    parts: [['Gemeinsame Werteachse','Nur gleiche Einheiten und Skalen sind direkt vergleichbar.'],['Kurvenbreite und Gipfel','Zeigen typische Wertebereiche und mögliche Regime. Die Glättung beeinflusst die sichtbare Form.'],['Vertikaler Versatz','Ordnet die Gruppen; er ist keine zusätzliche Messgröße.']],
    examples: [['ridge','Verschobene Gipfel: typische Betriebswerte ändern sich.'],['bimodal','Zwei Regime innerhalb einer Gruppe.']],
    limits: 'Dichteschätzungen sind keine exakten Stundenkurven. Eine seltene kritische Spitze kann trotz kleiner Dichte technisch wichtig sein. Die Form beweist keine physikalische Ursache.' },
  ramp: { purpose: 'Das Rampenhistogramm zeigt, wie schnell sich eine Messgröße pro Stunde ändert.',
    parts: [['Rampe','(Wert danach − Wert davor) / tatsächlicher Zeitabstand; z. B. MW/h oder pp/h.'],['Vorzeichen','Positive Werte bedeuten Zunahme, negative Abnahme.'],['Zeitgewicht','Jede gültige zusammenhängende Änderung wird mit ihrem tatsächlichen Zeitintervall gewichtet.']],
    examples: [['narrow','Viele kleine Änderungen nahe Null.'],['upperTail','Seltene starke Anstiege.'],['lowerTail','Seltene schnelle Abnahmen.']],
    limits: 'Fehlende Werte und Lücken werden nicht überbrückt. Eine stündliche Rampe sagt nichts über nicht aufgezeichnete Sekundenänderungen aus. MWh-Lieferungen dürfen nicht als Redispatch-Leistungsrampen interpretiert werden.' },
  acrossLodf: { purpose: 'LODF beschreibt die linearisierte Lastflussverlagerung auf einen überwachten Zweig infolge eines Ausfalls.',
    parts: [['Vorzeichen','Positive und negative LODF-Werte unterscheiden die Richtung der Verlagerung relativ zur Bezugsrichtung.'],['Balken','Vergleichen LODF je Betriebsmittel.'],['Zusammenhang','Ein hoher LODF zusammen mit zusätzlicher Auslastung kann auf einen relevanten Verlagerungspfad hindeuten.']],
    examples: [['lodf','Positive und negative Verlagerungen.'],['positive','Hoher LODF und große Auslastungsänderung können zusammen auftreten.']],
    limits: 'LODF ist eine linearisierte Sensitivität. Inselbildung, Nichtlinearitäten, Regelungen und Wechselwirkungen können seine Aussagekraft einschränken. Der Zusammenhang ersetzt keine vollständige Netzberechnung.' },
  n1Flow: { purpose: 'Der Sankey verbindet aufgezeichnete Kontingenzen mit den dadurch überlasteten Zweigen.',
    parts: [['Knoten','Links stehen Kontingenzen, rechts betroffene Betriebsmittel.'],['Verbindungen','Die Breite entspricht der beschrifteten gewichteten Studienzeit, nicht automatisch Leistung oder Energie.'],['Mehrere Kontingenzen','Mehrere hypothetische Ausfälle am selben Zeitpunkt sind mehrere Studienzustände, keine aufeinanderfolgenden Betriebsstunden.']],
    examples: [['sankey','Breite und schmale Verbindungen zeigen unterschiedliche Studienzeitbeiträge.']],
    limits: 'Gewichtete n-1-Studienzeitstunden sind keine tatsächliche Betriebsdauer und keine Eintrittswahrscheinlichkeit. Nicht aufgezeichnete Zellen sind nicht automatisch unkritisch.' },
  pareto: { purpose: 'Ein Pareto-Diagramm sortiert addierbare Beiträge und zeigt, wie stark sich ein Problem auf wenige Verursachungsorte konzentriert.',
    parts: [['Balken','Nichtnegative Beiträge in derselben Einheit.'],['Kumulative Linie','Aufsummierter Anteil bis zum jeweiligen Balken.'],['Vorzeichen','Mehrkosten und Einsparungen werden getrennt als Beträge betrachtet. Eine normale Prozentverteilung vorzeichenbehafteter Nettowerte wäre irreführend.']],
    examples: [['pareto','Wenige große Balken: starke Konzentration.'],['equal','Ähnliche Balken: breit verteiltes Problem.']],
    limits: 'Nur kompatible Größen dürfen addiert werden. Kosten, Energie und Verletzungsintensität werden nicht vermischt. Ein hoher Beitrag beweist keine physikalische Ursache; räumliche Lage und Wirkung sind getrennt zu prüfen.' },
  waterfall: { purpose: 'Der Waterfall zerlegt eine Redispatch-Kostendifferenz zwischen REF und Planung in nachvollziehbare Beiträge.',
    parts: [['Startbalken','Referenzkosten der tatsächlich paarweise vergleichbaren Kraftwerksstunden.'],['Schwebende Beiträge','Mehrkosten erhöhen, Einsparungen vermindern den fortlaufenden Saldo.'],['Endbalken','Planungskosten im identischen Vergleichsumfang. Die Beiträge müssen exakt zur Gesamtdifferenz führen.']],
    examples: [['waterfall','Positive und negative Beiträge führen vom Start zum Endsaldo.']],
    limits: 'Fehlende Referenz- oder Planungsstunden werden nicht als Null verwendet. Bei unvollständiger Paarabdeckung beschreibt der Waterfall ausdrücklich nur den vergleichbaren Teilumfang. Er erklärt eine Kostenrechnung, keine Ursache im Netz.' },
  frontier: { purpose: 'Die Pareto Frontier identifiziert Szenarien, die in den ausgewählten vergleichbaren technischen und wirtschaftlichen Kriterien nicht dominiert werden.',
    parts: [['Dominanz','Ein anderes Szenario ist in keinem Kriterium schlechter und in mindestens einem besser.'],['Frontier','Nicht dominierte Szenarien bilden eine Auswahl von Zielkonflikten, keine automatische Empfehlung.'],['Technische Zulässigkeit','Wird separat gekennzeichnet. Niedrige Kosten gleichen keine technische Grenzwertverletzung aus.']],
    examples: [['frontier','Dominierte Punkte liegen hinter der nicht dominierten Grenze.']],
    limits: 'Verglichen werden nur vollständig bekannte, vergleichbare Kriterien und Umfänge. Fehlende Kosten oder technische Daten machen ein Szenario nicht günstig oder zulässig. Eine Frontier ersetzt keine betriebliche Freigabe.' },
};

const COMPACT: Partial<Record<ChartKind, Explanation>> = {
  calendar: { purpose: 'Ein Kalendertag ist eine Zelle. Farbe beschreibt die gewählte Kennzahl; unbekannte Tage bleiben leer.', parts: [['Drill-down','Ein Klick wählt den tatsächlichen UTC-Tag für weitere Auswertungen.'],['Dauer und Anzahl','Betriebsmittelstunden, Anzahl kritischer Betriebsmittel und Kalenderstunden sind unterschiedliche Größen.']], examples: [['calendar','Einzelne kritische Tage gegenüber regelmäßigem Auftreten.']], limits: 'Fehlende Tage und unvollständige Lieferungen sind keine Nullwerte.' },
  exceedance: { purpose: 'Die Darstellung zählt gültige Zeitintervalle jenseits einer gewählten Grenze.', parts: [['Strenge Überschreitung','Ein Wert genau auf der Grenze zählt nicht als Verletzung.'],['Nenner','Nur gültige Dauer gehört zur relativen Häufigkeit.']], examples: [['violation','Kurze Spitzen und häufige Überschreitungen unterscheiden.']], limits: 'Ohne gültige Werte ist die Dauer unbekannt, nicht null.' },
  acrossLoading: { purpose: 'Absolute Belastung, thermische Reserve und zeitgleiche Änderungen gegen REF getrennt bewerten.', parts: [['Reserve','Gültiger Grenzwert minus aktuelle Auslastung, in Prozentpunkten.'],['Zeitgleiche Änderung','Planung(t) − REF(t), nicht die Differenz zweier unabhängiger Maxima.']], examples: [['quadrant','Eine Entlastung kann weiterhin absolut überlastet sein.']], limits: 'Ohne zeitgleich gültiges REF ist die relative Wirkung unbekannt.' },
  acrossVoltage: { purpose: 'Untere und obere Spannungsgrenzen sowie die Reserve zu beiden Seiten auswerten.', parts: [['Einheiten','p.u. und kV werden in getrennten Darstellungen ausgewertet.'],['Reserve','Der kleinere Abstand zu unterem oder oberem Grenzwert. Negative Reserve ist eine Verletzung.']], examples: [['fan','Beide Grenzen eines Spannungsbands sind relevant.']], limits: 'Spannungsänderungen und absolute Verletzungen bleiben getrennte Befunde.' },
  n1BeforeAfter: { purpose: 'Zeigt die Belastung vor und nach derselben aufgezeichneten Kontingenz.', parts: [['Vorher / Nachher','Gleicher Zweig und identischer Studienzeitpunkt sind Voraussetzung.']], examples: [['lodf','Die Verbindung zeigt die Veränderung, die Endpunkte die absoluten Werte.']], limits: 'Hypothetische Studienzustände sind keine tatsächliche Betriebsdauer.' },
  contingencyHeatmap: { purpose: 'Kontingenzen stehen auf einer Achse und überwachte Betriebsmittel auf der anderen.', parts: [['Zelle','Eine aufgezeichnete Auswirkung im gewählten Umfang.'],['Auswahl','Klick auf eine Zelle übernimmt Kontingenz und Betriebsmittel für weitere Auswertungen.']], examples: [['matrix','Leere Zellen bedeuten unbekannt oder nicht aufgezeichnet.']], limits: 'Sparse-Aufzeichnung darf nicht durch künstliche Nullwerte vervollständigt werden.' },
};

function Example({ shape, kind }: { shape: string; kind: ChartKind }) {
  const color='var(--grid-primary)';
  const density=(x:number)=>shape==='bimodal'?Math.exp(-(((x-32)/12)**2))+.8*Math.exp(-(((x-110)/15)**2)):shape==='narrow'?Math.exp(-(((x-72)/10)**2)):shape==='upperTail'?Math.exp(-(((x-48)/16)**2))+.22*Math.exp(-(((x-90)/38)**2)):shape==='lowerTail'?Math.exp(-(((x-104)/16)**2))+.22*Math.exp(-(((x-60)/38)**2)):Math.exp(-(((x-72)/43)**2));
  const samples=Array.from({length:81},(_,i)=>({x:i*1.8,d:density(i*1.8)}));
  const points=Array.from({length:24},(_,i)=>{const x=18+i*6.6;const y=shape==='negative'?20+i*2.8:shape==='cloud'?18+(i*37%67):shape==='curve'?88-Math.sin(i/8)*60:shape==='frontier'?30+Math.pow(23-i,1.5)*.42+(i%3)*9:85-i*2.5+(i%3)*5;return {x,y};});
  const violin=['boxplot','ridgeline'].includes(kind)&&['narrow','wide','bimodal','upperTail','lowerTail','violation'].includes(shape);
  const distribution=['narrow','wide','bimodal','upperTail','lowerTail','bins'].includes(shape);
  const lineShapes=['flat','steep','violation'].includes(shape)&&!violin;
  const bars=Array.from({length:shape==='bins'?5:12},(_,i)=>shape==='pareto'?70*Math.exp(-i*.6):shape==='equal'?35:density(i*144/(shape==='bins'?4:11))*65);
  const explanation=violin?'Wert ↑ · Breite = Dichte':kind==='histogram'||kind==='ramp'?'Werte → · Höhe = gültige Dauer':shape==='fan'?'Profilzeit → · Band = Streuung':shape==='waterfall'?'Beiträge → · Höhe = Kosten':shape==='sankey'?'Verbindungsbreite = Studienzeit':'X → · Y ↑';
  return <svg viewBox="0 0 200 130" role="img" aria-label={`Schematisches Beispiel: ${shape}. ${explanation}`}>
    <path d="M14 10V98H185" fill="none" stroke="currentColor" opacity=".3"/>
    {violin?<>
      <path d={'M'+samples.map(p=>`${96+p.d*29},${96-p.x*.56}`).join('L')+'L'+[...samples].reverse().map(p=>`${96-p.d*29},${96-p.x*.56}`).join('L')+'Z'} fill={color} fillOpacity=".3" stroke={color}/>
      {shape==='violation'&&<><path d="M22 38H175" stroke="#ef4444" strokeDasharray="4 3"/><text x="130" y="30" fontSize="9" fill="#ef4444">Grenze</text></>}
    </>:['positive','negative','cloud','curve','frontier','hexbin','quadrant'].includes(shape)?<>
      {shape==='quadrant'&&<><path d="M15 95L180 12M105 10V98M14 45H185" fill="none" stroke="currentColor" opacity=".35" strokeDasharray="4 3"/><text x="20" y="27" fontSize="9" fill="currentColor">neu</text><text x="125" y="27" fontSize="9" fill="currentColor">fortbestehend</text><text x="125" y="87" fontSize="9" fill="currentColor">behoben</text></>}
      {points.map((p,i)=>shape==='hexbin'?<path key={i} d="M0,-6L5.2,-3L5.2,3L0,6L-5.2,3L-5.2,-3Z" transform={`translate(${p.x},${p.y})`} fill={color} opacity={.15+i%5*.16}/>:<circle key={i} cx={p.x} cy={p.y} r={3.5} fill={shape==='frontier'&&i%3!==0?'var(--grid-muted)':color} opacity=".7"/>)}
    </>:shape==='fan'?<><path d="M14 75Q45 58 70 30T120 55T185 30L185 82Q145 85 120 80T70 62T14 90Z" fill={color} opacity=".2"/><path d="M14 83Q45 70 70 46T120 67T185 55" fill="none" stroke={color} strokeWidth="2"/><text x="20" y="21" fontSize="9" fill="currentColor">Median + Perzentilband</text></>:shape==='ridge'?<>{[0,1,2].map(i=><path key={i} d={`M16 ${36+i*27}Q${40+i*30} ${-8+i*27} ${90+i*25} ${36+i*27}H185`} fill={color} fillOpacity=".2" stroke={color}/>)}</>:shape==='episodes'?<><circle cx="40" cy="25" r="12" fill={color}/><circle cx="152" cy="76" r="12" fill={color}/><text x="21" y="15" fontSize="9" fill="currentColor">kurz / stark</text><text x="104" y="93" fontSize="9" fill="currentColor">lang / schwach</text></>:shape==='sankey'?<><path d="M20 25C90 25 90 35 170 35" stroke={color} strokeWidth="22" opacity=".6" fill="none"/><path d="M20 80C90 80 90 60 170 60" stroke="var(--grid-warning)" strokeWidth="9" fill="none"/></>:shape==='waterfall'?<>{[[0,50],[50,75],[75,55],[0,55]].map(([a,b],i)=><g key={i}><rect x={20+i*42} y={96-Math.max(a,b)} width="25" height={Math.abs(b-a)} fill={b<a?'var(--grid-success)':color} opacity=".7"/><text x={20+i*42} y="108" fontSize="9" fill="currentColor">{['REF','+25','−20','Plan'][i]}</text></g>)}</>:shape==='lodf'?<><path d="M14 54H185" stroke="currentColor" opacity=".3"/>{[-.7,.3,.9,-.2].map((v,i)=><rect key={i} x={30+i*38} y={v>0?54-v*40:54} width="22" height={Math.abs(v)*40} fill={v>0?color:'var(--grid-success)'}/>)}</>:shape==='matrix'||shape==='calendar'?<>{Array.from({length:30},(_,i)=><rect key={i} x={18+i%6*26} y={15+Math.floor(i/6)*16} width="23" height="13" fill={color} opacity={i%7===0?.03:.15+(i*13%9)/11}/>)}</>:lineShapes?<path d={shape==='flat'?'M15 30L125 35L180 90':shape==='violation'?'M15 15L45 35L100 65L180 92':'M15 12Q35 70 65 75L180 90'} fill="none" stroke={color} strokeWidth="3"/>:distribution||['pareto','equal'].includes(shape)?<>{bars.map((v,i)=><rect key={i} x={18+i*160/bars.length} y={96-v} width={145/bars.length} height={v} fill={color} opacity=".75"/>)}</>:null}
    <text x="14" y="123" fontSize="9" fill="currentColor">{explanation}</text>
  </svg>;
}

const DEMO=[{v:30,w:600},{v:42,w:900},{v:48,w:1800},{v:55,w:2200},{v:62,w:1500},{v:75,w:900},{v:95,w:600},{v:120,w:260}];
const total=DEMO.reduce((s,p)=>s+p.w,0);
const pdf=(v:number)=>DEMO.reduce((s,p)=>s+p.w/total*Math.exp(-.5*((v-p.v)/8)**2)/(8*Math.sqrt(2*Math.PI)),0);

function ViolinAnatomy() {
  const [threshold,setThreshold]=useState(100);
  const clip=useId().replace(/:/g,'');
  const density=Array.from({length:141},(_,v)=>({v,d:pdf(v)}));
  const max=Math.max(...density.map(p=>p.d));
  const y=(v:number)=>310-v*2;
  const path='M'+density.map(p=>`${230+p.d/max*85},${y(p.v)}`).join('L')+'L'+[...density].reverse().map(p=>`${230-p.d/max*85},${y(p.v)}`).join('L')+'Z';
  const quantile=(p:number)=>{let c=0;return DEMO.find(v=>{c+=v.w;return c>=p*total;})!.v;};
  const estimated=density.filter(p=>p.v>threshold).reduce((s,p)=>s+p.d,0);
  const exact=DEMO.filter(p=>p.v>threshold).reduce((s,p)=>s+p.w,0);
  return <section className="violin-anatomy"><h4>Beschriftete Anatomie · synthetisches Beispiel</h4>
    <svg viewBox="0 0 620 345" role="img" aria-label="Violin Plot mit Dichtekontur, Median, Quartilen, Whiskern, Minimum, Maximum und veränderlichem Grenzwert">
      <defs><clipPath id={clip}><rect x="130" y="0" width="200" height={y(threshold)}/></clipPath></defs>
      <path d={path} fill="var(--grid-primary)" fillOpacity=".22" stroke="var(--grid-primary)"/>
      <path d={path} fill="#ef4444" fillOpacity=".55" clipPath={`url(#${clip})`}/>
      <path d={`M230 ${y(30)}V${y(75)}M210 ${y(30)}H250M210 ${y(75)}H250`} stroke="currentColor"/>
      {[95,120].map(v=><circle key={v} cx="230" cy={y(v)} r="3.5" fill="currentColor"/>)}
      <text x="12" y={y(75)+4} fill="currentColor" fontSize="11">Whisker bis 75 %</text>
      <text x="12" y={y(120)+20} fill="currentColor" fontSize="11">Ausreißer: 95 / 120 %</text>
      <text x="455" y={y(55)} fill="currentColor" fontSize="11">IQR = Q3 − Q1</text>
      <rect x="216" y={y(quantile(.75))} width="28" height={y(quantile(.25))-y(quantile(.75))} fill="var(--grid-surface)" stroke="currentColor"/>
      {[['Minimum',30],['Q1',quantile(.25)],['Median',quantile(.5)],['Q3',quantile(.75)],['Maximum',120]].map(([label,v])=><g key={label}><path d={`M210 ${y(Number(v))}H350`} stroke="currentColor" opacity=".5"/><text x="360" y={y(Number(v))+4} fill="currentColor" fontSize="12">{label} · {v}</text></g>)}
      <path d={`M120 ${y(threshold)}H500`} stroke="#ef4444" strokeDasharray="5 3"/><text x="12" y={y(threshold)+4} fill="#ef4444" fontSize="12">Grenze {threshold} %</text>
      <text x="100" y="22" fill="currentColor" fontSize="12">Auslastung ↑</text><text x="150" y="335" fill="currentColor" fontSize="12">← geschätzte Dichte →</text>
    </svg>
    <label>Grenze: {threshold} %<input type="range" min="20" max="130" value={threshold} onChange={e=>setThreshold(Number(e.target.value))}/></label>
    <p>Geschätzte KDE-Fläche oberhalb der Grenze: {(estimated*100).toFixed(1)} % ≈ {(estimated*total).toFixed(0)} h bei {total.toLocaleString('de-DE')} gültigen Stunden.</p>
    <p>Exakt aus den Beispielwerten: {exact.toLocaleString('de-DE')} h. Glättung verteilt Masse um die Beobachtungen; deshalb sind KDE-Schätzung und exakte Überschreitungsdauer verschieden.</p>
  </section>;
}

/** Purpose, components, how to read the shapes and the limits of a chart; null for a kind without a description. */
export function ChartExplanation({ kind, mode }: { kind: ChartKind; mode?: string }) {
  const info=INFO[kind] ?? COMPACT[kind];
  if (!info && kind!=='overlay' && kind!=='timeline') return null;
  const basic=info ?? {purpose:kind==='timeline'?'Die gemeinsame Zeitachse zeigt bekannte Ereignisse und Datenlücken ohne erfundene Zwischenwerte.':'Unveränderte Werte können mit bewusst gewählter Aggregation, gleitenden Mittelwerten und Grenzlinien kombiniert werden.',parts:[['Zeit und Einheit','Alle Zeiten sind UTC. Zeitaggregation und grafische Reduktion werden getrennt ausgewiesen.'],['Fehlende Werte','Lücken werden nicht mit Null ersetzt oder überbrückt.']],examples:[],limits:'Summen von Prozentwerten oder Spannungen sind keine sinnvolle Zeitaggregation. Ein Mittelwert kann kurze Spitzen verdecken.'} satisfies Explanation;
  const modeText:Record<string,string>={boxplot:'Boxplot: Die Box und ihre Lage beschreiben Quartile und Median; die Whisker ergänzen die Streuung außerhalb der Box. Es wird keine Dichtekontur benötigt.',violin:'Violin: Im Mittelpunkt steht die geschätzte Dichtekontur. Die Form zeigt keine zeitliche Reihenfolge.',violinBox:'Violin + Boxplot: Die geschätzte Kontur ergänzt exakte gewichtete Quartile, Whisker und Extremwerte.',cumulative:'Kumulative Überschreitung: Auf X liegt die Schwelle, auf Y die exakt gültige Dauer mit Wert oberhalb dieser Schwelle.',cost:'Cost Duration Curve: Tatsächlich gelieferte vollständige Kraftwerksstunden werden nach Kosten sortiert. Die Kurve lässt keine zeitliche Reihenfolge erkennen.',hexbin:'Hexbin: Die Farbe entspricht der aufsummierten gültigen Dauer pro sechseckiger Klasse. Die Kennzahlen werden vor jeder grafischen Reduktion berechnet.',colour:'Die dritte Farbmessgröße muss zum selben Zeitstempel gehören. Fehlende Farbwerte bleiben unbekannt.',delta:'Zeitgleiche Differenz: Planung(t) minus REF(t). Unabhängig ermittelte Extremwerte werden nicht voneinander abgezogen.',reserve:'Reserve: Abstand zum gültigen Betriebsgrenzwert. Negative Reserven kennzeichnen eine absolute Verletzung.',bars:'Balken: Vorzeichen und Einheit jeder Größe beachten; der LODF beschreibt eine Sensitivität.'};
  const content={...basic,purpose:(mode&&modeText[mode]?modeText[mode]+' ':'')+basic.purpose,
    parts:kind==='boxplot'&&mode==='boxplot'?basic.parts.filter(([term])=>!['Dichtekontur','Glättung und Normalisierung','Grenzwert und Fläche'].includes(term)):basic.parts};
  return <div className="chart-info-body"><p>{content.purpose}</p>{kind==='boxplot'&&mode!=='boxplot'&&<ViolinAnatomy/>}
        <dl>{content.parts.map(([term,text])=><div key={term}><dt>{term}</dt><dd>{text}</dd></div>)}</dl>
        {!!content.examples.length&&<><h4>Formen lesen · schematische Beispiele</h4><div className="chart-info-examples">{content.examples.map(([shape,text])=><figure key={shape}><Example shape={shape} kind={kind}/><figcaption>{text}</figcaption></figure>)}</div></>}
        <aside><h4>Grenzen der Aussagekraft</h4><p>{content.limits}</p></aside>
        <p className="ab-sub">Beispielgrafiken sind didaktische Illustrationen, keine Ergebnisse der geöffneten Netzberechnung. Es werden beim Öffnen dieser Erklärung keine Ergebnisdaten abgefragt.</p>
      </div>;
}

export default function ChartInfoDialog({ kind, mode, unit }: { kind: ChartKind; mode?: string; unit?: string }) {
  const dialog=useRef<HTMLDialogElement>(null);
  const id=useId();
  const [open,setOpen]=useState(false);
  if (!(INFO[kind] ?? COMPACT[kind]) && kind!=='overlay' && kind!=='timeline') return null;
  return <><button type="button" className="ab-info" aria-label="Diagramm erklären" title="Zweck, Bestandteile und Interpretation" onClick={()=>{setOpen(true);dialog.current?.showModal();}}>i</button>
    <dialog ref={dialog} className="chart-info-dialog" aria-labelledby={id} onClose={()=>setOpen(false)} onClick={e=>{if(e.target===e.currentTarget)dialog.current?.close();}}>
      <header><div><h3 id={id}>Diagramm verstehen</h3><p>{mode ? `Aktuelle Darstellung: ${mode}` : 'Zweck und Interpretation'}{unit ? ` · ${unit}` : ''}</p></div><button type="button" className="ab-chip" onClick={()=>dialog.current?.close()} aria-label="Erklärung schließen">Schließen ✕</button></header>
      {open&&<ChartExplanation kind={kind} mode={mode}/>}
    </dialog></>;
}
