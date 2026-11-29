import {
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

/** Optical layers sit behind the content; text and engineering colours are never displaced. */
export function LiquidGlassSurface({
  children,
  className = "",
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  const pending = useRef(0);
  useEffect(() => () => cancelAnimationFrame(pending.current), []);
  return (
    <div
      {...props}
      className={`liquid-glass ${className}`}
      onPointerMove={(event) => {
        props.onPointerMove?.(event);
        if (
          event.pointerType !== "mouse" ||
          pending.current ||
          window.matchMedia("(prefers-reduced-motion: reduce)").matches
        )
          return;
        const node = event.currentTarget,
          x = event.clientX,
          y = event.clientY;
        pending.current = requestAnimationFrame(() => {
          pending.current = 0;
          const r = node.getBoundingClientRect();
          node.style.setProperty("--glass-x", `${x - r.left}px`);
          node.style.setProperty("--glass-y", `${y - r.top}px`);
        });
      }}
    >
      <span className="liquid-glass__optics" aria-hidden />
      <span className="liquid-glass__rim" aria-hidden />
      {children}
    </div>
  );
}
export function LiquidGlassButton({
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`dashboard-glass-button lp-button ${className}`}
    />
  );
}
export function LiquidGlassToolbar({
  children,
  className = "",
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <LiquidGlassSurface
      {...props}
      role="group"
      className={`lp-toolbar ${className}`}
    >
      {children}
    </LiquidGlassSurface>
  );
}
export function LiquidGlassTooltip({
  text,
  x,
  y,
}: {
  text: string;
  x: number;
  y: number;
}) {
  return createPortal(
    <div
      className="lp-nav-tooltip"
      role="tooltip"
      style={{ left: Math.min(innerWidth - 250, x), top: Math.max(8, y) }}
    >
      <LiquidGlassSurface>{text}</LiquidGlassSurface>
    </div>,
    document.body,
  );
}
export function LiquidGlassInspector({
  children,
  title,
  onClose,
  className = "",
}: {
  children: ReactNode;
  title: string;
  onClose: () => void;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
  }, [title]);
  return (
    <aside className={`lp-inspector ${className}`} aria-label={title}>
      <LiquidGlassSurface>
        <div
          ref={ref}
          tabIndex={-1}
          className="lp-inspector__body"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              onClose();
            }
          }}
        >
          <header className="lp-inspector__head">
            <span>Ergebnis-Inspector</span>
            <LiquidGlassButton
              aria-label="Inspector schließen"
              onClick={onClose}
            >
              <X size={17} />
            </LiquidGlassButton>
          </header>
          {children}
        </div>
      </LiquidGlassSurface>
    </aside>
  );
}
export function LiquidGlassDialog({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null),
    id = useId();
  useEffect(() => {
    const node = dialog.current;
    const previous = document.activeElement;
    if (node && !node.open) node.showModal();
    return () => {
      node?.close();
      if (previous instanceof HTMLElement) previous.focus();
    };
  }, []);
  return createPortal(
    <dialog
      ref={dialog}
      className="lp-dialog"
      aria-labelledby={id}
      onKeyDownCapture={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          onClose();
        }
      }}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <LiquidGlassSurface>
        <header>
          <h2 id={id}>{title}</h2>
          <LiquidGlassButton aria-label="Dialog schließen" onClick={onClose}>
            <X size={18} />
          </LiquidGlassButton>
        </header>
        {children}
      </LiquidGlassSurface>
    </dialog>,
    document.body,
  );
}
export function LiquidGlassOptics() {
  return (
    <svg className="lp-filter-definitions" aria-hidden>
      <defs>
        <filter
          id="gridlens-glass-refraction"
          x="-10%"
          y="-10%"
          width="120%"
          height="120%"
          colorInterpolationFilters="sRGB"
        >
          <feTurbulence
            type="fractalNoise"
            baseFrequency="0.012 0.022"
            numOctaves="2"
            seed="8"
            result="noise"
          />
          <feGaussianBlur in="noise" stdDeviation="1.5" result="soft-noise" />
          <feDisplacementMap
            in="SourceGraphic"
            in2="soft-noise"
            scale="7"
            xChannelSelector="R"
            yChannelSelector="B"
          />
        </filter>
      </defs>
    </svg>
  );
}
