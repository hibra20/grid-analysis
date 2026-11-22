import { lazy, Suspense } from 'react';
import ErrorBoundary from './components/ErrorBoundary';
import AnalysisProvider from './components/AnalysisProvider';
import ScenarioSelectionProvider from './components/ScenarioSelectionProvider';
import DataValidationProvider from './components/DataValidationProvider';
import GridFilterProvider from './components/GridFilterProvider';
// Each workspace loads its own page; the standalone map does not download the dashboard's chart gallery.
const DashboardPage = lazy(()=>import('./pages/DashboardPage'));
const NetworkPage = lazy(()=>import('./pages/NetworkPage'));
export default function App() {
  return <Suspense fallback={<div className="min-h-screen bg-[var(--grid-bg)] text-[var(--grid-muted)] p-8">Loading…</div>}><ErrorBoundary label="Outage Assessment"><AnalysisProvider><DataValidationProvider><ScenarioSelectionProvider><GridFilterProvider>{window.location.pathname==='/network' ? <NetworkPage/> : <DashboardPage page={window.location.pathname==='/charts' ? 'charts' : 'evaluation'} />}</GridFilterProvider></ScenarioSelectionProvider></DataValidationProvider></AnalysisProvider></ErrorBoundary></Suspense>;
}
