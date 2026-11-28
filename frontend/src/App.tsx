import { lazy, Suspense } from 'react';
import ErrorBoundary from './components/ErrorBoundary';
import AnalysisProvider from './components/AnalysisProvider';
import ScenarioSelectionProvider from './components/ScenarioSelectionProvider';
import DataValidationProvider from './components/DataValidationProvider';
import GridFilterProvider from './components/GridFilterProvider';
import CoffeeLoader from './components/ui/CoffeeLoader';
// Each workspace loads its own page; the standalone map does not download the dashboard's chart gallery.
const DashboardPage = lazy(()=>import('./pages/DashboardPage'));
const NetworkPage = lazy(()=>import('./pages/NetworkPage'));
export default function App() {
  return <Suspense fallback={<div className="grid-theme-scope min-h-screen bg-[var(--grid-bg)] flex items-center justify-center"><CoffeeLoader size="lg" label="GridLens wird geladen …" /></div>}><ErrorBoundary label="GridLens"><AnalysisProvider><DataValidationProvider><ScenarioSelectionProvider><GridFilterProvider>{window.location.pathname==='/network' ? <NetworkPage/> : <DashboardPage page={window.location.pathname==='/charts' ? 'charts' : 'evaluation'} />}</GridFilterProvider></ScenarioSelectionProvider></DataValidationProvider></AnalysisProvider></ErrorBoundary></Suspense>;
}
