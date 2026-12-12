/**
 * AnimatedButton – a button wrapper that adds (look and motion in ui-system.css):
 *  • springy press (scale-down on tap/click)
 *  • smooth hover lift
 *  • ripple burst on pointer-down
 *  • disabled state handled gracefully (no motion when disabled)
 *
 * Usage:
 *   <AnimatedButton variant="primary" onClick={…}>Add</AnimatedButton>
 *   <AnimatedButton variant="ghost" size="sm" icon={<PdfIcon />}>PDF</AnimatedButton>
 */
import { useRef, useState, type ButtonHTMLAttributes } from 'react';

// -- types --------------------------------------------------------------------

export type ButtonVariant =
  | 'primary'   // filled with the theme's primary colour
  | 'secondary' // ghost bordered
  | 'ghost'     // barely-there
  | 'danger'    // red
  | 'success'   // green
  | 'csv'       // same as primary
  | 'pdf';      // neutral raised

export type ButtonSize = 'xs' | 'sm' | 'md' | 'lg';

interface AnimatedButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children'> {
  children: React.ReactNode;
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Icon shown to the LEFT of children */
  icon?: React.ReactNode;
  /** Icon shown to the RIGHT of children */
  iconRight?: React.ReactNode;
  /** Show a spinner instead of icon (keeps width stable) */
  loading?: boolean;
  /** Passed through to the native button */
  disabled?: boolean;
  className?: string;
}

// -- variant tokens ------------------------------------------------------------

// Colours, shadows and the pill shape of every variant come from ui-system.css
// (.dashboard-glass-button--<variant>); only spacing and type size are set here.
const SIZE_CLASS: Record<ButtonSize, string> = {
  xs: 'px-2.5 py-0.5 text-[11px] gap-1',
  sm: 'px-3 py-1 text-xs gap-1.5',
  md: 'px-4 py-1.5 text-sm gap-2',
  lg: 'px-5 py-2.5 text-base gap-2.5',
};

// -- ripple --------------------------------------------------------------------

interface Ripple { id: number; x: number; y: number }

// -- component -----------------------------------------------------------------

export default function AnimatedButton({
  children,
  variant = 'primary',
  size = 'sm',
  icon,
  iconRight,
  loading = false,
  disabled = false,
  className = '',
  onClick,
  onPointerDown,
  ...rest
}: AnimatedButtonProps) {
  const [ripples, setRipples] = useState<Ripple[]>([]);
  const rippleCounter = useRef(0);
  const buttonRef = useRef<HTMLButtonElement>(null);

  function handlePointerDown(e: React.PointerEvent<HTMLButtonElement>) {
    if (disabled || loading) return;
    onPointerDown?.(e);
    if (!buttonRef.current) return;
    const rect = buttonRef.current.getBoundingClientRect();
    const id = ++rippleCounter.current;
    setRipples((prev) => [...prev, { id, x: e.clientX - rect.left, y: e.clientY - rect.top }]);
    setTimeout(() => setRipples((prev) => prev.filter((r) => r.id !== id)), 600);
  }

  const isInert = disabled || loading;

  return (
    <button
      ref={buttonRef}
      type="button"
      disabled={isInert}
      onPointerDown={handlePointerDown}
      onClick={isInert ? undefined : onClick}
      // lift, press scale and colours come from ui-system.css
      className={[
        'animated-button relative inline-flex items-center justify-center font-semibold',
        'overflow-hidden select-none cursor-pointer',
        'disabled:cursor-not-allowed disabled:opacity-40',
        'dashboard-glass-button',
        `dashboard-glass-button--${variant}`,
        SIZE_CLASS[size],
        className,
      ].join(' ')}
      {...rest}
    >
      {/* ripple layer */}
      {ripples.map((r) => (
        <span
          key={r.id}
          aria-hidden
          style={{
            position: 'absolute',
            left: r.x,
            top: r.y,
            width: 8,
            height: 8,
            borderRadius: '50%',
            background: 'currentColor',
            opacity: 0.22,
            transform: 'translate(-50%,-50%) scale(1)',
            animation: 'btn-ripple 0.55s ease-out forwards',
            pointerEvents: 'none',
          }}
        />
      ))}

      {/* spinner or icon left */}
      {loading ? (
        <span
          aria-hidden
          className="h-3.5 w-3.5 rounded-full border-2 border-current border-t-transparent animate-spin shrink-0"
        />
      ) : icon ? (
        <span aria-hidden className="shrink-0 leading-none">{icon}</span>
      ) : null}

      <span className="truncate">{children}</span>

      {iconRight && !loading && (
        <span aria-hidden className="shrink-0 leading-none">{iconRight}</span>
      )}
    </button>
  );
}
