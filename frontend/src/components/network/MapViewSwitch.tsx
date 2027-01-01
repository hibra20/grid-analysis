import type { MapNetwork } from '../../util/map/mapViews';
import './mapViewSwitch.css';

/** Geographic map or single line of the same data set. Left: map, right: single line. */
export default function MapViewSwitch({ network, name, onChange }: { network: MapNetwork; name: string; onChange: (name: string) => void }) {
  const { geo, plan } = network.views;
  if (!geo || !plan) return null;
  const isPlan = name === plan;
  return <button type="button" role="switch" className="map-view-switch" aria-checked={isPlan} aria-label="Single Line statt Geokarte"
    onClick={() => onChange(isPlan ? geo : plan)}>
    <span data-active={!isPlan}>Geokarte</span><i aria-hidden /><span data-active={isPlan}>Single Line</span>
  </button>;
}
