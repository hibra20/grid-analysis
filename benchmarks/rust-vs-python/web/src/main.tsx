// Benchmark harness: the same React and ECharts versions as the product. The backend is chosen by ?api=…
import { useEffect, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import * as echarts from 'echarts';
import { painted, settings, type Timed } from './data';
import { NetworkMap } from './map';
import { scenarios } from './scenarios';

export interface Charts { series: (data: Timed) => Promise<void>; analytics: (data: Timed[]) => Promise<void> }

const query = new URLSearchParams(window.location.search);
settings.api = query.get('api') ?? 'http://127.0.0.1:8801';
settings.format = query.get('format') ?? 'binary';
settings.impl = query.get('impl') ?? 'columnar';

const pairs = (x: ArrayLike<number>, y: ArrayLike<number | null>) =>
  Array.from({ length: x.length }, (_, i) => [x[i], y[i] === y[i] ? y[i] : null]);

function App() {
  const mapHost = useRef<HTMLDivElement>(null);
  const chartHosts = useRef<(HTMLDivElement | null)[]>([]);
  useEffect(() => {
    const instances = chartHosts.current.map((host) => echarts.init(host!, null, { renderer: 'canvas' }));
    const base = { animation: false, grid: { left: 50, right: 16, top: 24, bottom: 24 } };
    const charts: Charts = {
      async series(data) {
        const t = data.columns.t as number[];
        const times = t.map((s) => s * 1000);
        instances[0].setOption({ ...base, legend: {}, xAxis: { type: 'time' }, yAxis: [{ type: 'value' }, { type: 'value' }],
          series: ['P', 'Q', 'I', 'U'].map((name, k) => ({ name, type: 'line', showSymbol: false, sampling: 'lttb',
            yAxisIndex: k < 2 ? 0 : 1, data: pairs(times, data.columns[name]) })) }, true);
        await painted();
      },
      async analytics([histogram, density, aggregate, stats]) {
        instances[1].setOption({ ...base, title: { text: 'Histogram P' }, xAxis: { type: 'category', data: Array.from(histogram.columns.bin as number[]) },
          yAxis: {}, series: [{ type: 'bar', data: Array.from(histogram.columns.count as number[]) }] }, true);
        instances[2].setOption({ ...base, title: { text: 'Density U' }, xAxis: { type: 'value', scale: true }, yAxis: {},
          series: [{ type: 'line', showSymbol: false, data: pairs(density.columns.x, density.columns.density) }] }, true);
        const days = (aggregate.columns.bucket as number[]).map((s) => s * 1000);
        instances[3].setOption({ ...base, title: { text: 'Daily Q' }, xAxis: { type: 'time' }, yAxis: {},
          series: ['min', 'mean', 'max'].map((name) => ({ name, type: 'line', showSymbol: false, data: pairs(days, aggregate.columns[name]) })) }, true);
        const s = stats.columns;
        instances[4].setOption({ ...base, title: { text: 'Quartiles I' }, xAxis: { type: 'category', data: ['I'] }, yAxis: {},
          series: [{ type: 'boxplot', data: [[s.min[0], s.q25[0], s.median[0], s.q75[0], s.max[0]]] }] }, true);
        await painted();
      },
    };
    const map = new NetworkMap(mapHost.current!);
    void fetch(`${settings.api}/info`).then((r) => r.json()).then((manifest) => {
      (window as any).bench = scenarios(map, charts, manifest);
    });
    return () => instances.forEach((i) => i.dispose());
  }, []);
  return <div className="layout">
    <div className="map" ref={mapHost}><div className="tooltip">—</div></div>
    <div className="charts">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="chart" ref={(node) => { chartHosts.current[i] = node; }} />)}</div>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);
