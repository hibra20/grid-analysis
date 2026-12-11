import { Map } from 'lucide-react';

/** Shortcut to the network map, retaining the current calculation. */
export default function NetworkMapOrb({ href }: { href: string }) {
  return (
    <div className="map-orb-stage">
      <a className="map-orb" href={href} aria-label="Netzkarte öffnen" title="Netzkarte öffnen">
        <Map className="map-orb__map-icon" size={26} aria-hidden />
      </a>
      <span className="map-orb__caption">Netzkarte</span>
    </div>
  );
}
