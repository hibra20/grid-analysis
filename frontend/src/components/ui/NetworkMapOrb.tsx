/*
 * From Uiverse.io by Surush0098 - https://uiverse.io/Surush0098/curvy-cat-31
 * MIT License, Copyright (c) Surush0098 (so)
 *
 * Adapted to React and the dashboard's CSS (styles in index.css, `.map-orb*`): a glass orb that lets a dark ball roll
 * out on hover. Here it opens the network map; the link keeps the chosen calculation.
 */
export default function NetworkMapOrb({ href }: { href: string }) {
  return (
    <div className="map-orb-stage">
      <a className="map-orb" href={href} aria-label="Netzkarte öffnen" title="Netzkarte öffnen">
        <span className="map-orb__ball" aria-hidden>
          <span className="map-orb__ball-body">
            <span className="map-orb__ball-shine" />
            <span className="map-orb__ball-rim" />
          </span>
        </span>
        <span className="map-orb__glass" aria-hidden>
          <span className="map-orb__glass-body">
            <span className="map-orb__glass-tint" />
            <span className="map-orb__glass-highlight" />
            <span className="map-orb__glass-grain" />
            <span className="map-orb__glass-sweep" />
            <span className="map-orb__icon">
              <svg viewBox="0 0 38 57" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M19 28.5C19 23.8056 22.8056 20 27.5 20H33.5V37H27.5C22.8056 37 19 33.1944 19 28.5Z" fill="#0ACF83" />
                <path d="M19 45.5C19 50.1944 22.8056 54 27.5 54C32.1944 54 36 50.1944 36 45.5V37H27.5C22.8056 37 19 40.8056 19 45.5Z" fill="#1ABCFE" />
                <path d="M19 11.5C19 16.1944 22.8056 20 27.5 20H33.5V11.5C33.5 6.80558 32.1944 3 27.5 3C22.8056 3 19 6.80558 19 11.5Z" fill="#FF7262" />
                <path d="M4.5 20H10.5C15.1944 20 19 16.1944 19 11.5C19 6.80558 15.1944 3 10.5 3C5.80558 3 4.5 6.80558 4.5 11.5V20Z" fill="#F24E1E" />
                <path d="M4.5 28.5C4.5 33.1944 8.05584 37 12.75 37H19V20H12.75C8.05584 20 4.5 23.8056 4.5 28.5Z" fill="#A259FF" />
              </svg>
            </span>
          </span>
        </span>
      </a>
      <span className="map-orb__caption">Netzkarte</span>
    </div>
  );
}
