import { useCallback, type CSSProperties, type MouseEvent } from 'react';
import { ArrowRight } from 'lucide-react';
import { clearCache } from '../api/client';
import AnalysisPicker from '../components/AnalysisPicker';
import Bookmarks from '../components/Bookmarks';
import BuildIdentity from '../components/BuildIdentity';
import CompareDialog from '../components/CompareDialog';
import DataQualityIndicator from '../components/DataQualityIndicator';
import DatabaseGraphDialog from '../components/DatabaseGraphDialog';
import DatabasePicker from '../components/DatabasePicker';
import LimitsDialog from '../components/LimitsDialog';
import ShareLink from '../components/ShareLink';
import CinematicThemeSwitch from '../components/ui/cinematic-theme-switcher';
import NetworkMapOrb from '../components/ui/NetworkMapOrb';
import { useOutageManagement } from '../hooks/useOutageManagement';
import { useThemeMode } from '../hooks/useThemeMode';
import { START_STATIONS, workspaceDefinition, workspaceHref, type WorkspaceId } from '../util/workspaces';
import { STATION_ART } from './stationArt';
import './start.css';

export default function StartPage({ onSelect, onOpen, inert }: {
  onSelect: (id: WorkspaceId, event: MouseEvent<HTMLAnchorElement>) => void;
  onOpen: (id: WorkspaceId) => void;
  /** A window covers the page: it must not take focus or clicks. */
  inert: boolean;
}) {
  const [themeMode, setThemeMode] = useThemeMode();
  const search = window.location.search;
  const outageOverview = useOutageManagement(useCallback(() => clearCache(), []));
  const mapSearch = new URLSearchParams(search);
  mapSearch.delete('view');
  return (
    <div className="grid-theme-scope dashboard-shell start-page" inert={inert}>
      <div className="world-map" aria-hidden />
      <header className="start-page__bar">
        <div className="dashboard-topbar__brand">
          <DatabasePicker refreshKey={0} />
          <DataQualityIndicator overview={outageOverview} page="evaluation" search={search} onNavigate={onOpen} />
        </div>
        <AnalysisPicker refreshKey={0} />
        <div className="dashboard-topbar__actions">
          <Bookmarks />
          <CompareDialog refreshKey={0} />
          <ShareLink />
          <DatabaseGraphDialog refreshKey={0} />
          <LimitsDialog />
          <CinematicThemeSwitch value={themeMode} onChange={setThemeMode} />
        </div>
      </header>
      <main className="start-page__main">
        <h1 className="start-page__title"><strong>Multi-Source</strong> Intelligence<span className="sr-only"> Dashboard</span></h1>
        <p className="start-page__lead">Netzanalyse · Szenarienbewertung · Entscheidungsunterstützung</p>
        <nav aria-label="Analysebereiche">
          <ol className="start-line">
            {START_STATIONS.map(({ id, title }) => (
              <li key={id} className="start-station">
                <a href={workspaceHref(id, search)} onClick={(event) => onSelect(id, event)} title={workspaceDefinition(id).description} style={{ '--accent': STATION_ART[id].accent } as CSSProperties}>
                  <svg className="start-station__glyph" viewBox="0 0 140 92" aria-hidden>{STATION_ART[id].art}</svg>
                  <span className="start-station__text">
                    <strong>{title}</strong>
                    <span>{STATION_ART[id].question}</span>
                    <i aria-hidden><ArrowRight size={14} /></i>
                  </span>
                  <span className="start-station__node" aria-hidden />
                </a>
              </li>
            ))}
          </ol>
        </nav>
      </main>
      <footer className="start-page__footer"><BuildIdentity /></footer>
      {/* Above the backdrop of a window by its z-index, so it leaves while one is open. */}
      {!inert && <div className="map-entry"><NetworkMapOrb href={mapSearch.size ? `/network?${mapSearch}` : '/network'} /></div>}
    </div>
  );
}
