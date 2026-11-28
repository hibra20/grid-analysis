import type { ChartPanel } from '../api/chartAnalysis';

export function interpretChart(panel: ChartPanel): string {
  const found=panel.rows;
  if (!found.length) return 'Für diesen Umfang liegen keine auswertbaren Ergebnisse vor. Daraus folgt keine technische Unbedenklichkeit.';
  if (panel.kind==='violin'||panel.kind==='ridgeline') {
    const tails=found.filter(r=>typeof r.minimum==='number'&&typeof r.maximum==='number'&&typeof r.q1==='number'&&typeof r.q3==='number'
      && r.maximum-r.minimum>0&&(r.q3-r.q1)/(r.maximum-r.minimum)<.3);
    const violated=found.some(r=>typeof r.violation_hours==='number'&&r.violation_hours>0);
    return `${tails.length ? 'Bei einem Teil der Gruppen liegen die mittleren Betriebszustände eng zusammen; die Extremwerte reichen deutlich darüber hinaus. Seltene Spitzen verdienen daher eine getrennte Prüfung.' : 'Die mittleren Betriebszustände verteilen sich über einen breiteren Wertebereich. Unterschiede zwischen Gruppen können auf wechselnde Betriebsregime hindeuten.'}${violated?' Es sind tatsächlich gemessene Grenzwertverletzungen enthalten; ihre Dauer ist unabhängig von der geglätteten Kontur zu beurteilen.':''} Eine physikalische Ursache lässt sich aus der Verteilungsform allein nicht ableiten.`;
  }
  if (panel.kind==='pareto') {
    const total=panel.total??found.reduce((s,r)=>s+(typeof r.y==='number'?r.y:0),0);
    const share=found.slice(0,3).reduce((s,r)=>s+(typeof r.y==='number'?r.y:0),0)/(total||1);
    return total<=0?'Keine positiven addierbaren Beiträge im gewählten Umfang. Fehlende Daten bleiben davon getrennt.':share>=.8
      ? 'Der überwiegende Beitrag konzentriert sich auf die ersten drei dargestellten Gruppen. Eine gezielte Untersuchung dieser Betriebsmittel oder Teilnetze ist aussagekräftiger als ein reiner Netzmittelwert.'
      : 'Die Beiträge sind über mehrere Gruppen verteilt. Die gezeigte Verteilung belegt damit mehrere Beitragsorte; die physikalische Wirksamkeit einer Maßnahme ist separat zu prüfen.';
  }
  if (panel.kind==='scatter'||panel.kind==='hexbin') {
    const r=panel.correlation;
    if (r==null) return 'Eine Größe ist konstant oder es fehlen ausreichend vergleichbare zeitgleiche Werte. Ein Korrelationskoeffizient ist deshalb nicht definiert.';
    return `${Math.abs(r)>=.7?'Die gepaarten Werte besitzen eine deutliche gemeinsame Rang- oder lineare Struktur.':Math.abs(r)>=.3?'Ein Teil der Änderungen ist gemeinsam strukturiert; zugleich besteht eine erhebliche Streuung.':'Der gewählte Koeffizient zeigt nur eine schwache gemeinsame Struktur. Nichtlineare Beziehungen oder getrennte Betriebsregime können trotzdem vorliegen.'} Die Dichtebereiche zeigen, welche Zustände häufig vorkommen. Dieser statistische Zusammenhang beweist keine Ursache.`;
  }
  if (panel.kind==='frontier') return found.some(r=>r.frontier===true)
    ? 'Nicht dominierte Szenarien bieten unterschiedliche technische und wirtschaftliche Zielkonflikte. Technisch unzulässige Szenarien bleiben auch bei günstigen Kosten unzulässig; unvollständige Kriterien werden nicht als günstige Nullwerte gewertet.'
    : 'Es liegen keine vollständig vergleichbaren Kriterien für eine belastbare Frontier vor. Fehlende Kosten oder technische Daten dürfen keine scheinbare Dominanz erzeugen.';
  if (panel.kind==='calendar') {
    const known=found.filter(r=>typeof r.y==='number'),positive=known.filter(r=>Number(r.y)>0);
    return `${known.length<found.length?'Ein Teil der Tage besitzt keine vollständige Aussage; diese Tage sind nicht als unkritisch zu lesen. ':''}${positive.length<known.length*.2?'Die dargestellte positive Kennzahl konzentriert sich auf wenige aufgezeichnete Tage.':'Die dargestellte positive Kennzahl tritt an mehreren aufgezeichneten Tagen auf; ein einzelner Spitzenfall beschreibt das Verhalten nicht vollständig.'} Einzelne Tage können für die zeitliche Detailanalyse ausgewählt werden.`;
  }
  if (panel.cost_duration) return panel.positive_cost_top_decile_share!=null
    ? panel.positive_cost_top_decile_share>=.5?'Die teuersten zehn Prozent der gültigen Lieferdauer tragen mehr als die Hälfte der positiven Kosten. Die Kostenbelastung ist auf außergewöhnlich teure Intervalle konzentriert.':'Positive Kosten verteilen sich über mehr als nur die teuersten zehn Prozent der gültigen Lieferdauer. Wiederkehrende Kostenintervalle sind für die Bewertung wesentlich.'
    :'Ohne positive vollständig bekannte Kosten lässt sich keine Konzentration positiver Kosten bestimmen.';
  if (panel.kind==='episodes') {
    const intensities=found.map(r=>typeof r.intensity==='number'?r.intensity:0).sort((a,b)=>b-a);
    const total=panel.total_intensity??intensities.reduce((a,b)=>a+b,0);
    const concentrated=total>0&&intensities.slice(0,3).reduce((a,b)=>a+b,0)/total>=.8;
    return (concentrated?'Die drei stärksten dargestellten Episoden tragen mindestens 80 % der gesamten Verletzungsintensität. ':'Die Verletzungsintensität verteilt sich über mehrere Episoden. ')+ 'Dauer und Spitzenhöhe müssen gemeinsam gelesen werden: Eine kurze starke Verletzung unterscheidet sich betrieblich von einer lange anhaltenden schwachen. Datenlücken unterbrechen die gesicherte Episode; die lineare Intensität ist kein Schadensmodell.';
  }
  if (panel.kind==='waterfall') return panel.complete
    ? 'Die dargestellten Beiträge erklären die Differenz im vollständigen vergleichbaren Lieferumfang. Mehrkosten und Einsparungen bleiben getrennt erkennbar.'
    : 'Die Beiträge erklären ausschließlich den paarweise vergleichbaren Teil der Lieferung. Fehlende Gegenwerte wurden ausgeschlossen; der Endsaldo ist keine Aussage über unbekannte Gesamtkosten.';
  if (panel.kind==='fan') {
    const spreads=found.flatMap(r=>{if(!Array.isArray(r.bands))return [];const bands=r.bands as number[][];const q1=bands.find(p=>p[0]===25)?.[1],q3=bands.find(p=>p[0]===75)?.[1];return q1!==undefined&&q3!==undefined?[q3-q1]:[];});
    const average=spreads.reduce((a,b)=>a+b,0)/(spreads.length||1),maximum=spreads.reduce((a,b)=>Math.max(a,b),0);
    return (maximum>average*2?'Die Streuung konzentriert sich auf einzelne Profilzeiten. Ein einheitliches Band über den gesamten Tag würde diese Unterschiede verdecken. ':'Die Streuung ist über die gültigen Profilintervalle vergleichsweise gleichmäßig verteilt. ')+ 'Die Hüllkurve enthält Extremwerte, die nicht gemeinsam an einem einzigen Tag aufgetreten sein müssen.';
  }
  return 'Die Interpretation gilt ausschließlich für den angezeigten Umfang und seine gültige Abdeckung. Zeitgleiche Änderungen, absolute Grenzverletzungen und fehlende Vergleichsdaten müssen getrennt beurteilt werden.';
}
