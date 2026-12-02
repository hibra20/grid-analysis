/**
 * Chart template registry.
 *
 * Every dynamically addable chart on the dashboard is described here as data,
 * decoupled from rendering. `ChartTemplatePicker` reads this registry to build
 * the searchable, category-grouped gallery, and `DynamicChartCard` switches on
 * `kind` to fetch the right data source and render the matching ECharts
 * component.
 *
 * The PowerFactory export delivers loading (L), voltage (U) and, for branches, loads, generators and
 * external grids, active power (P), reactive power (Q) and current (I). Explicit Redispatch deliveries
 * add hourly cost and energy of the generators.
 */

export type ChartCategory = 'timeseries' | 'distribution' | 'correlation' | 'scenarioEvaluation' | 'economy';
export const CATEGORY_LABELS: Record<ChartCategory, string> = {
  timeseries: 'Zeitliche Analyse', distribution: 'Statistische Verteilungen', correlation: 'Statistische Zusammenhänge',
  scenarioEvaluation: 'Netztechnische Bewertung', economy: 'Wirtschaftliche Bewertung',
};
export const CATEGORY_ORDER: ChartCategory[] = ['timeseries', 'distribution', 'correlation', 'scenarioEvaluation', 'economy'];

/** How many source signals the template consumes. */
export type SignalArity = 'none' | 'one' | 'two' | 'three' | 'multi';

export const ARITY_LABELS: Record<SignalArity, string> = {
  none: 'All scenarios',
  one: 'One signal',
  two: 'Two signals',
  three: 'Three signals',
  multi: 'Several signals',
};

/** Discriminator consumed by DynamicChartCard to pick the fetch + render path. */
export type ChartKind =
  // Across-scenarios evaluation (no signals needed; reads the saved scenario results):
  | 'acrossLoading'
  | 'acrossDelta'
  | 'acrossLodf'
  | 'acrossLodfBars'
  | 'acrossVoltage'
  | 'acrossVoltageDelta'
  // n-1 contingency analysis of a scenario (reads the recorded n-1 cells):
  | 'n1BeforeAfter'
  | 'n1Flow'
  // Charts of saved signals:
  | 'overlay'
  | 'aggTrend'
  | 'histogram'
  | 'durationCurve'
  | 'correlationScatter'
  | 'correlationScatter3'
  | 'correlationScatter3d'
  | 'correlationMatrix'
  | 'boxplot'
  | 'exceedance'
  // Client-side derived (computed from already-loaded raw timeseries):
  | 'rollingEnvelope'
  | 'thresholdBands'
  | 'anomalyScore'
  | 'voltageCompliance'
  | 'fan' | 'calendar' | 'timeline' | 'episodes' | 'ridgeline' | 'ramp' | 'quadrant' | 'contingencyHeatmap' | 'pareto' | 'waterfall' | 'costDuration' | 'frontier';

export interface ChartTemplate {
  analytical?: boolean;
  categories?: ChartCategory[];
  id: string;
  kind: ChartKind;
  /** Short chart name shown on the card. */
  name: string;
  /** The engineering question this chart answers. */
  question: string;
  category: ChartCategory;
  /** Measurement types the user selects the source FROM, e.g. ['P','Q']. Empty = any. */
  measurements: string[];
  /**
   * Component-level charts derive their result from several measurements of ONE
   * equipment (e.g. the correlation matrix uses all measurements). The picker then
   * selects a COMPONENT, not a single measurement signal.
   */
  componentLevel?: boolean;
  arity: SignalArity;
  /**
   * Evaluates the saved scenarios as a whole instead of selected signals: no source selection,
   * the chart reads the scenario results itself (see components/across/AcrossChartBody).
   */
  scenarioLevel?: boolean;
  /** Show the equipment-count and equipment-type options of the scenario evaluation charts. */
  needsScenarioOptions?: boolean;
  /** Show a numeric threshold input in the config panel. */
  needsThreshold?: boolean;
  /** Show a configurable list of threshold levels. */
  needsThresholdLevels?: boolean;
  /** Override the generic "Threshold" label (e.g. "Nominal voltage"). */
  thresholdLabel?: string;
  /** Default value for the threshold input. */
  thresholdDefault?: number;
  /** Default values for multi-threshold charts. */
  thresholdLevelsDefault?: number[];
  /** Show min/max voltage compliance percentage inputs. */
  needsVoltageBand?: boolean;
  /** Default lower voltage limit, expressed as percent of nominal voltage. */
  voltageMinPercentDefault?: number;
  /** Default upper voltage limit, expressed as percent of nominal voltage. */
  voltageMaxPercentDefault?: number;
  /** Show an AVG/MIN/MAX/SUM selector. */
  needsAggregation?: boolean;
  /** Show a resolution / bucket selector. */
  needsResolution?: boolean;
  /** Show Y-axis scaling controls (auto/manual min-max, linear/log).
   * Meaningful for templates rendered with a numeric y-axis. */
  needsYAxisControl?: boolean;
  /** Show a single-vs-combined layout toggle (histogram with 2+ signals). */
  needsHistogramMode?: boolean;
  /** Show the boxplot bucketing selector (hour/weekday/month/weekday-weekend). */
  needsBoxplotGroupBy?: boolean;
  /** Show a single-vs-combined layout toggle (boxplot with 2+ signals). */
  needsBoxplotMode?: boolean;
  /** Show the correlation-statistic selector (Pearson/Spearman/Kendall). */
  needsCorrelationMethod?: boolean;
}

const entry = (id: string, kind: ChartKind, name: string, question: string, category: ChartCategory,
  arity: SignalArity = 'none', extras: Partial<ChartTemplate> = {}): ChartTemplate => ({
  id, kind, name, question, category, arity, measurements: [], analytical: true,
  scenarioLevel: arity === 'none', needsScenarioOptions: arity === 'none', ...extras,
});

export const CHART_TEMPLATES: ChartTemplate[] = [
  entry('scenario-timeseries', 'overlay', 'Szenario-Zeitreihen', 'Gespeicherte Zeitreihen ausgewählter Betriebsmittel (auch Generatoren, Lasten, externe Netze) und Szenarien vergleichen; Messgröße wählbar, auch stündliche Redispatch-Kosten und -Energie je Kraftwerk.', 'timeseries', 'none', { scenarioLevel: true }),
  entry('timeseries-overlay', 'overlay', 'Zeitreihe', 'Rohwerte, Überlagerung, Aggregation, gleitender Mittelwert und kombinierbare Grenz- und Spannungsbänder.', 'timeseries', 'multi'),
  entry('fan-profile', 'fan', 'Fan Chart', 'Wie unterscheiden sich typische Tages-, Wochen- und Jahresprofile einschließlich Perzentilbändern?', 'timeseries', 'multi'),
  entry('calendar-heatmap', 'calendar', 'Calendar Heatmap', 'An welchen Tagen treten Verletzungen, hohe Kosten oder fehlende Ergebnisse auf?', 'timeseries'),
  entry('event-timeline', 'timeline', 'Event Timeline / Gantt', 'Freischaltungen, Grenzwertverletzungen, Redispatch und fehlende Ergebnisse auf einer gemeinsamen Zeitachse.', 'timeseries'),
  entry('violation-episodes', 'episodes', 'Episoden-Plot', 'Kurze intensive und lang anhaltende Grenzwertverletzungen unterscheiden.', 'timeseries'),
  entry('exceedance-threshold', 'exceedance', 'Threshold Exceedance', 'Wie viele gültige Stunden liegen jenseits der gewählten Grenze?', 'timeseries', 'one', { needsThreshold: true }),
  entry('histogram', 'histogram', 'Histogramm', 'Absolute und relative zeitgewichtete Häufigkeiten vollständiger Ergebniswerte.', 'distribution', 'multi'),
  entry('duration-curve', 'durationCurve', 'Dauer- und Überschreitungskurve', 'Sortierte Werte oder exakte kumulative Überschreitungsstunden; optional explizite Redispatch-Kosten.', 'distribution', 'multi', { categories: ['economy'] }),
  entry('boxplot-distribution', 'boxplot', 'Violin Plot / Boxplot', 'Dichte, Quartile und Extremwerte gruppiert nach Zeit, Betriebsmitteln oder Betriebszuständen.', 'distribution', 'multi'),
  entry('ridgeline', 'ridgeline', 'Ridgeline Plot', 'Betriebsregime mehrerer Monate, Grids oder Szenarien als gestaffelte Verteilungen vergleichen.', 'distribution', 'multi'),
  entry('ramp-rate', 'ramp', 'Ramp Rate Histogram', 'Änderungsgeschwindigkeit mit tatsächlichen Zeitabständen; Datenlücken werden nicht überbrückt.', 'distribution', 'multi'),
  entry('correlation-scatter', 'correlationScatter', 'Scatterplot / Hexbin Plot', 'Zeitgleiche Zusammenhänge mit optionaler dritter Farbmessgröße, Regression und Dichtedarstellung.', 'correlation', 'multi'),
  entry('correlation-matrix', 'correlationMatrix', 'Korrelationsmatrix', 'Pearson, Spearman oder Kendall für die Messgrößen eines Betriebsmittels.', 'correlation', 'one', { componentLevel: true }),
  entry('quadrant', 'quadrant', 'Quadranten-Plot', 'Identische Betriebsmittel und Zeitpunkte in REF und Planung vergleichen.', 'correlation'),
  entry('across-loading-range', 'acrossLoading', 'Auslastungsanalyse', 'Absolute Auslastung, Bereich, zeitgleiche Änderung und thermische Reserve.', 'scenarioEvaluation'),
  entry('across-voltage', 'acrossVoltage', 'Spannungsanalyse', 'Spannungsband, Extrema, zeitgleiche Änderung und elektrische Reserven.', 'scenarioEvaluation'),
  entry('across-lodf', 'acrossLodf', 'LODF-Analyse', 'Betriebsmittelbezogene Balken oder Zusammenhang zwischen LODF und zeitgleicher Auslastungsänderung.', 'scenarioEvaluation'),
  entry('n1-before-after', 'n1BeforeAfter', 'n-1 Before/After', 'Vorher- und Nachherbelastung je Kontingenz und betroffenem Zweig.', 'scenarioEvaluation', 'none', { analytical: false }),
  entry('n1-flow', 'n1Flow', 'n-1 Sankey', 'Kontingenzen, betroffene Zweige und gewichtete Studienzeitstunden.', 'scenarioEvaluation', 'none', { analytical: false }),
  entry('contingency-heatmap', 'contingencyHeatmap', 'Contingency Heatmap', 'Aufgezeichnete Kontingenzfolgen und fehlende Vergleichszellen sichtbar machen.', 'scenarioEvaluation'),
  entry('pareto', 'pareto', 'Pareto Chart', 'Addierbare Verletzungsbeiträge oder getrennte Redispatch-Mehrkosten und Einsparungen.', 'scenarioEvaluation', 'none', { categories: ['economy'] }),
  entry('waterfall', 'waterfall', 'Waterfall Chart', 'Wie setzen sich zeitgleich vergleichbare Redispatch-Kostendifferenzen zusammen?', 'economy'),
  entry('pareto-frontier', 'frontier', 'Pareto Frontier', 'Nicht dominierte Szenarien; technische Zulässigkeit bleibt unabhängig von Kosten.', 'economy'),
];

export const TEMPLATE_ALIASES: Record<string, string> = {
  'aggregated-trend': 'timeseries-overlay', 'rolling-envelope': 'timeseries-overlay',
  'multi-threshold-lines': 'timeseries-overlay', 'voltage-compliance': 'timeseries-overlay',
  'across-overload-time':'calendar-heatmap',
  'anomaly-score': 'timeseries-overlay', 'correlation-scatter-3d': 'correlation-scatter',
  'correlation-scatter-3d-view': 'correlation-scatter', 'across-delta': 'across-loading-range',
  'across-voltage-delta': 'across-voltage', 'across-lodf-bars': 'across-lodf',
};
export function getTemplate(id: string): ChartTemplate | undefined {
  return CHART_TEMPLATES.find(t => t.id === (TEMPLATE_ALIASES[id] ?? id));
}
