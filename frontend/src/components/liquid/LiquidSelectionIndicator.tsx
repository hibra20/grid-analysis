import { useEffect, useState, type RefObject } from "react";

export default function LiquidSelectionIndicator({
  container,
  identity,
}: {
  container: RefObject<HTMLElement | null>;
  identity: string;
}) {
  const [box, setBox] = useState({ top: 0, height: 42, visible: false });
  useEffect(() => {
    const node = container.current;
    if (!node) return;
    const measure = () => {
      const item = node.querySelector<HTMLElement>('[data-selected="true"]');
      const a = node.getBoundingClientRect(),
        b = item?.getBoundingClientRect();
      const next = b
        ? {
            top: b.top - a.top + node.scrollTop,
            height: b.height,
            visible: true,
          }
        : { top: 0, height: 42, visible: false };
      setBox((old) =>
        old.top === next.top &&
        old.height === next.height &&
        old.visible === next.visible
          ? old
          : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [container, identity]);
  return (
    <span
      className="lp-selection-lens"
      aria-hidden
      style={{
        transform: `translate3d(0,${box.top}px,0)`,
        height: box.height,
        opacity: box.visible ? 1 : 0,
      }}
    />
  );
}
