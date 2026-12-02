import { useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { GraphChart } from 'echarts/charts';
import { LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { fetchDatabaseGraph, type DatabaseGraph as Graph, type GraphNode } from '../api/databaseGraph';
import ReactECharts from './charts/ReactECharts';
import { useChartTheme } from '../hooks/useChartTheme';
import { loadError } from '../util/loadError';
import CoffeeLoader from './ui/CoffeeLoader';
import './databaseGraph.css';

echarts.use([GraphChart, LegendComponent, TooltipComponent, CanvasRenderer]);

const size = (bytes: number | null) => bytes === null ? '–' : bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${(bytes / 1e6).toFixed(1)} MB`;
const rowsText = (n: GraphNode) => `${n.rows.toLocaleString('de-DE')}${n.exact ? '' : '+'}`;

/**
 * One picture of the open database: every table as a node (size = rows, colour = topic), every reference as an
 * arrow (solid: declared in the file, dashed: recognised by a shared key column). A click shows the table's columns,
 * rows and relations. The numbers come from the file itself.
 */
export default function DatabaseGraph() {
  const theme = useChartTheme();
  const [graph, setGraph] = useState<Graph | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [hideEmpty, setHideEmpty] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchDatabaseGraph(controller.signal).then(setGraph)
      .catch((failure: unknown) => { if (!controller.signal.aborted) setError(loadError(failure).message); });
    return () => controller.abort();
  }, []);

  const shown = useMemo(() => (graph?.nodes ?? []).filter((n) => !hideEmpty || n.rows > 0), [graph, hideEmpty]);
  const groups = useMemo(() => [...new Set((graph?.nodes ?? []).map((n) => n.group))], [graph]);
  const matches = (n: GraphNode) => !query.trim() || n.id.toLowerCase().includes(query.trim().toLowerCase())
    || n.columns.some((c) => c.name.toLowerCase().includes(query.trim().toLowerCase()));

  const option = useMemo(() => {
    if (!graph) return null;
    const ids = new Set(shown.map((n) => n.id));
    const degree = new Map<string, number>();
    for (const e of graph.edges) for (const id of [e.from, e.to]) degree.set(id, (degree.get(id) ?? 0) + 1);
    return {
      color: theme.palette,
      tooltip: {
        backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder, textStyle: { color: theme.text },
        formatter: (p: { dataType: string; data: { name: string; rows?: number; exact?: boolean; columns?: number; source?: string; target?: string; keys?: string } }) =>
          p.dataType === 'edge' ? `${p.data.source} → ${p.data.target}<br/>${p.data.keys}`
            : `<b>${p.data.name}</b><br/>${(p.data.rows ?? 0).toLocaleString('de-DE')}${p.data.exact ? '' : '+'} rows · ${p.data.columns} columns`,
      },
      legend: { top: 0, type: 'scroll', textStyle: { color: theme.text }, data: groups },
      series: [{
        type: 'graph', layout: 'force', roam: true, top: 44, left: 8, right: 8, bottom: 8, zoom: 0.9, draggable: true, edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 7,
        force: { repulsion: 170, gravity: 0.12, edgeLength: [50, 120], layoutAnimation: true },
        categories: groups.map((name) => ({ name })),
        label: { show: true, color: theme.text, fontSize: 11, position: 'right' },
        emphasis: { focus: 'adjacency', lineStyle: { width: 3 } },
        lineStyle: { color: theme.mutedText, opacity: 0.55, curveness: 0.1 },
        data: shown.map((n) => ({
          id: n.id, name: n.id, category: groups.indexOf(n.group), rows: n.rows, exact: n.exact, columns: n.columns.length,
          symbolSize: 10 + Math.min(34, Math.log10(n.rows + 1) * 6) + Math.min(8, (degree.get(n.id) ?? 0)),
          itemStyle: { opacity: matches(n) ? 1 : 0.18,
            borderColor: n.id === selected ? theme.text : 'transparent', borderWidth: n.id === selected ? 3 : 0 },
          label: { show: matches(n) },
        })),
        links: graph.edges.filter((e) => ids.has(e.from) && ids.has(e.to)).map((e) => ({
          source: e.from, target: e.to, keys: e.columns.join(', '),
          lineStyle: { type: e.declared ? 'solid' : 'dashed' },
        })),
      }],
    };
  // `selected` only restyles the ring; the force layout restarts only when the data changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, shown, groups, theme, query, selected]);

  const node = graph?.nodes.find((n) => n.id === selected) ?? null;
  const relations = node && graph ? graph.edges.filter((e) => e.from === node.id || e.to === node.id) : [];

  if (error) return <p role="alert" className="ab-empty">{error}</p>;
  if (!graph || !option) return <CoffeeLoader minHeight={320} label="Datenbank wird gelesen …" />;
  return (
    <div className="dbg">
      <aside className="dbg__side">
        <h4>{graph.name}</h4>
        <p className="ab-sub">{size(graph.bytes)} · Layout {graph.layout ?? '–'} · {graph.nodes.length} Tabellen · {graph.edges.length} Beziehungen</p>
        <p className="ab-sub" title={graph.path}>Rohwerte: {graph.values.files} Parquet-Dateien in {graph.values.folder} ({size(graph.values.bytes)}). Die Zeitreihenwerte liegen dort, nicht in der Tabelle analysis_values.</p>
        <h5>Inhalt</h5>
        <dl className="dbg__content">
          {graph.content.map((c, i) => <div key={c.label + i}><dt>{c.label}</dt><dd>{typeof c.value === 'number' ? c.value.toLocaleString('de-DE') : c.value}{c.unit && ` ${c.unit}`}</dd></div>)}
        </dl>
      </aside>
      <section className="dbg__main">
        <div className="ab-chips">
          <input type="search" className="ab-control" aria-label="Tabelle oder Spalte suchen" placeholder="Tabelle oder Spalte suchen …" value={query} onChange={(e) => setQuery(e.target.value)} />
          <label className="chart-check"><input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />Leere Tabellen ausblenden</label>
          <span className="ab-sub">Knotengröße = Zeilen · durchgezogen = deklarierter Verweis, gestrichelt = gleiche Schlüsselspalte</span>
        </div>
        <ReactECharts echarts={echarts} option={option} style={{ height: 520 }} exportName="datenbank-graph"
          onEvents={{ click: (event) => { const p = event as { dataType?: string; data?: { id?: string } }; if (p.dataType === 'node' && p.data?.id) { const id = p.data.id; setSelected((current) => (current === id ? null : id)); }; } }} />
      </section>
      <aside className="dbg__side dbg__detail">
        {!node ? <p className="ab-sub">Eine Tabelle anklicken: Spalten, Zeilen und Beziehungen.</p> : <>
          <h4>{node.id}</h4>
          <p className="ab-sub">{node.group} · {rowsText(node)} Zeilen · {node.columns.length} Spalten · {node.indexes} Indizes{node.exact ? '' : ' (Zählung bei 1 Mio. abgebrochen)'}</p>
          <h5>Beziehungen</h5>
          <ul className="dbg__list">
            {relations.length === 0 && <li className="ab-sub">keine erkannt</li>}
            {relations.map((e) => <li key={e.from + e.to}>
              <button type="button" className="ab-chip" onClick={() => setSelected(e.from === node.id ? e.to : e.from)}>{e.from === node.id ? `→ ${e.to}` : `← ${e.from}`}</button>
              <span className="ab-sub"> {e.columns.join(', ')}{e.declared ? '' : ' (erkannt)'}</span>
            </li>)}
          </ul>
          <h5>Spalten</h5>
          <ul className="dbg__list">
            {node.columns.map((c) => <li key={c.name}><code>{c.name}</code> <span className="ab-sub">{c.type || '–'}{c.key ? ' · Schlüssel' : ''}</span></li>)}
          </ul>
        </>}
      </aside>
    </div>
  );
}
