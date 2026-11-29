import { lazy, Suspense } from 'react';
import ErrorBoundary from './components/ErrorBoundary';
import AnalysisProvider from './components/AnalysisProvider';
import ScenarioSelectionProvider from './components/ScenarioSelectionProvider';
import DataValidationProvider from './components/DataValidationProvider';
import GridFilterProvider from './components/GridFilterProvider';
import CoffeeLoader from './components/ui/CoffeeLoader';
import SimulationTimeProvider from './components/SimulationTimeProvider';
import { LiquidGlassOptics } from './components/liquid/LiquidGlass';
import './liquid-precision.css';
// Each workspace loads its own page; the standalone map does not download the dashboard's chart gallery.
const DashboardPage = lazy(()=>import('./pages/DashboardPage'));
const NetworkPage = lazy(()=>import('./pages/NetworkPage'));
const IntelligencePage = lazy(()=>import('./pages/IntelligencePage'));
export default function App() {
  return <Suspense fallback={<div className="grid-theme-scope min-h-screen bg-[var(--grid-bg)] flex items-center justify-center"><CoffeeLoader size="lg" label="GridLens wird geladen …" /></div>}><ErrorBoundary label="GridLens"><LiquidGlassOptics/><AnalysisProvider><DataValidationProvider><ScenarioSelectionProvider><SimulationTimeProvider><GridFilterProvider>{window.location.pathname==='/network' ? <NetworkPage/> : window.location.pathname==='/intelligence'?<IntelligencePage/>:<DashboardPage page={window.location.pathname==='/charts' ? 'charts' : 'evaluation'} />}</GridFilterProvider></SimulationTimeProvider></ScenarioSelectionProvider></DataValidationProvider></AnalysisProvider></ErrorBoundary></Suspense>;
}
