import type { ReactNode } from 'react';
import type { WorkspaceId } from '../util/workspaces';

/* Each station asks the question its section answers and draws it with the objects of the grid. Flat, in the colours of
   their station, the same in both themes. The figures in the drawings are examples, not results. */
const BLUE = '#3f6f9a', SKY = '#8fb8d8', TEAL = '#3f9e97', MINT = '#9bd3c9', CORAL = '#d9634f', PEACH = '#efab97',
  AMBER = '#c9871f', SAND = '#f0cd85', GREEN = '#43875c', PLUM = '#7d6aa8', SLATE = '#8d8a86', INK = 'var(--grid-text)', SHEET = 'var(--grid-surface)';

const line = { fill: 'none', strokeLinecap: 'round', strokeLinejoin: 'round' } as const;
const word = (x: number, y: number, text: string, fill: string, size = 12) =>
  <text x={x} y={y} textAnchor="middle" fontSize={size} fontWeight="800" fill={fill}>{text}</text>;
const pylon = (x: number) => <path {...line} stroke={SLATE} strokeWidth="2.200"
  d={`M${x - 14} 74L${x - 3} 8h6l11 66M${x - 17} 20h34M${x - 14} 34h28M${x - 5} 20l12 14M${x + 5} 20L${x - 7} 34l18 16M${x + 7} 34L${x - 11} 50l24 24M${x + 11} 50L${x - 14} 74`} />;
const tick = (x: number, y: number, kind: 'ok' | 'warn' | 'bad') => <g>
  <circle cx={x} cy={y} r="9" fill={kind === 'ok' ? GREEN : kind === 'warn' ? AMBER : CORAL} />
  <path {...line} stroke="#fff" strokeWidth="2.500" d={kind === 'ok' ? `M${x - 4} ${y}l3 3 5-6`
    : kind === 'warn' ? `M${x} ${y - 4.500}v5m0 3.500v.1` : `M${x - 3.500} ${y - 3.500}l7 7m0-7l-7 7`} />
</g>;

export const STATION_ART: Record<WorkspaceId, { accent: string; question: string; art: ReactNode }> = {
  scenarios: { accent: BLUE, question: 'Was wird wann abgeschaltet?', art: <>
    {pylon(20)}{pylon(120)}<path {...line} stroke={BLUE} strokeWidth="3" d="M34 34h18M106 34H88v-8" />
    <path {...line} stroke={CORAL} strokeWidth="3.500" d="M56 34 90 12" /><circle cx="56" cy="34" r="4.500" fill={SHEET} stroke={CORAL} strokeWidth="2.500" />
    <rect x="44" y="60" width="52" height="19" rx="9.500" fill={CORAL} />{word(70, 74, 'AUS', '#fff', 13)}</> },
  assessment: { accent: TEAL, question: 'Darf freigeschaltet werden?', art: <>
    <rect x="22" y="4" width="96" height="84" rx="8" fill={SHEET} stroke={TEAL} strokeWidth="2" />{word(70, 22, 'S1 – S3', INK, 13)}
    {[38, 56, 74].map((y, i) => <g key={y}>{tick(40, y, (['ok', 'warn', 'bad'] as const)[i])}<rect x="56" y={y - 3} width="50" height="6" rx="3" fill={[GREEN, AMBER, CORAL][i]} opacity=".45" /></g>)}</> },
  loading: { accent: CORAL, question: 'Welche Leitung ist überlastet?', art: <>
    <g fill="none" strokeWidth="14"><path d="M22 70a48 48 0 0 1 24-41.600" stroke={GREEN} /><path d="M46 28.400a48 48 0 0 1 24-6.400" stroke={AMBER} />
      <path d="M70 22a48 48 0 0 1 33.900 14.100" stroke={PEACH} /><path d="M103.900 36.100A48 48 0 0 1 118 70" stroke={CORAL} /></g>
    <path d="M70 70 104 44" stroke={BLUE} strokeWidth="5" strokeLinecap="round" /><circle cx="70" cy="70" r="8" fill={BLUE} /></> },
  voltage: { accent: PLUM, question: 'Bleibt die Spannung im Band?', art: <>
    <path d="M14 70V48l20-12 16 10 22-26 20 30 20-16 16 14v22Z" fill={MINT} opacity=".55" />
    <path d="M14 30h114M14 62h114" stroke={TEAL} strokeWidth="1.600" strokeDasharray="6 4" />
    <path {...line} stroke={PLUM} strokeWidth="3" d="m14 48 20-12 16 10 22-26 20 30 20-16 16 14" />
    <path stroke={BLUE} strokeWidth="4" d="M14 72h114M34 68v10M72 68v10M110 68v10" />{tick(72, 12, 'bad')}{word(34, 90, 'kV', BLUE, 11)}</> },
  contingencies: { accent: AMBER, question: 'Was, wenn noch etwas ausfällt?', art: <>
    <path {...line} stroke={BLUE} strokeWidth="2" d="M38 16h66M32 22l38 56" /><path {...line} stroke={CORAL} strokeWidth="2.500" strokeDasharray="6 6" d="M108 22 72 76" />
    {[[30, 16], [112, 16], [70, 82]].map(([x, y]) => <rect key={x} x={x - 17} y={y - 5} width="34" height="10" rx="3" fill={BLUE} />)}
    <path d="m104 30-17 22h11l-9 20 24-27h-11l9-15Z" fill={CORAL} />{word(28, 62, 'N−1', AMBER, 20)}</> },
  compare: { accent: BLUE, question: 'Was ändert sich zur Referenz?', art: <>
    <path {...line} stroke={SLATE} strokeWidth="2" d="M10 82h120" />{([[18, 56, SLATE], [35, 34, BLUE], [52, 46, SLATE], [69, 24, BLUE], [86, 50, SLATE], [103, 40, BLUE]] as const).map(([x, y, fill]) =>
      <rect key={x} x={x} y={y} width="13" height={81 - y} rx="1.500" fill={fill} />)}{word(44, 16, 'Δ +14 %', CORAL, 15)}</> },
  redispatch: { accent: GREEN, question: 'Was kostet der Redispatch?', art: <>
    <rect x="12" y="52" width="15" height="34" fill={SLATE} opacity=".5" /><rect x="31" y="36" width="15" height="50" fill={GREEN} />
    <rect x="96" y="58" width="15" height="28" fill={SLATE} opacity=".5" /><rect x="115" y="42" width="15" height="44" fill={CORAL} />
    <path {...line} stroke={GREEN} strokeWidth="3.500" d="M24 34V8m-8 8 8-8 8 8" /><path {...line} stroke={CORAL} strokeWidth="3.500" d="M116 8v24m-8-8 8 8 8-8" />
    <circle cx="70" cy="42" r="20" fill={SAND} stroke={AMBER} strokeWidth="2.500" />{word(70, 51, '€', '#6b4a0c', 25)}</> },
  quality: { accent: GREEN, question: 'Sind die Ergebnisse verlässlich?', art: <>
    {[20, 48, 76].map((y, i) => <g key={y}><rect x="14" y={y - 3.500} width="82" height="7" rx="3.500" fill={i < 2 ? GREEN : CORAL} opacity=".55" />{tick(116, y, i < 2 ? 'ok' : 'bad')}</g>)}</> },
  charts: { accent: PLUM, question: 'Eigene Analyse und Visualisierung', art: <>
    <path d="M14 78V54l30-24 20 16 36-38 26 34v36Z" fill={SKY} /><path d="M14 78V70l30-20 24 12 26-12 32 16v12Z" fill={PEACH} />
    <path {...line} stroke={PLUM} strokeWidth="2.500" d="m14 54 30-24 20 16 36-38 26 34" />
    <circle cx="114" cy="66" r="18" fill={PLUM} /><path {...line} stroke="#fff" strokeWidth="4" d="M114 57v18M105 66h18" /></> },
  network: { accent: SLATE, question: '', art: null },
};
