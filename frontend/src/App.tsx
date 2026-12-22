import { lazy, Suspense } from 'react';
import ErrorBoundary from './components/ErrorBoundary';
import AnalysisProvider from './components/AnalysisProvider';
import ScenarioSelectionProvider from './components/ScenarioSelectionProvider';
import DataValidationProvider from './components/DataValidationProvider';
import GridFilterProvider from './components/GridFilterProvider';
import CoffeeLoader from './components/ui/CoffeeLoader';
import SimulationTimeProvider from './components/SimulationTimeProvider';
import SectionExpansionProvider from './components/SectionExpansionProvider';
import './liquid-precision.css';
import './ui-system.css';
import { legacyIntelligenceHref } from './util/workspaces';
// Each workspace loads its own page; the standalone map does not download the dashboard's chart gallery.
const DashboardPage = lazy(()=>import('./pages/DashboardPage'));
const HomePage = lazy(()=>import('./pages/HomePage'));
const NetworkPage = lazy(()=>import('./pages/NetworkPage'));
const legacyHref = legacyIntelligenceHref(window.location.pathname, window.location.search, window.location.hash);
if (legacyHref) window.history.replaceState(window.history.state, '', legacyHref);
export default function App() {
  return <Suspense fallback={<div className="grid-theme-scope min-h-screen bg-[var(--grid-bg)] flex items-center justify-center"><CoffeeLoader size="lg" label="Multi-Source Intelligence Dashboard wird geladen …" /></div>}><ErrorBoundary label="Multi-Source Intelligence Dashboard"><AnalysisProvider><DataValidationProvider><ScenarioSelectionProvider><SimulationTimeProvider><GridFilterProvider><SectionExpansionProvider>{window.location.pathname==='/network' ? <NetworkPage/>:window.location.pathname==='/charts' ? <DashboardPage page="charts"/> : <HomePage/>}</SectionExpansionProvider></GridFilterProvider></SimulationTimeProvider></ScenarioSelectionProvider></DataValidationProvider></AnalysisProvider></ErrorBoundary></Suspense>;
}
