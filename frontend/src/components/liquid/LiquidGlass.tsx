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

/** Shared matte surface for navigation, toolbars and dialogs. */
export function LiquidGlassSurface({
  children,
  className = "",
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      {...props}
      className={`liquid-glass ${className}`}
    >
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
