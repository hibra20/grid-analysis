import { FoldVertical, UnfoldVertical } from 'lucide-react';
import { useSectionExpansion } from '../../hooks/useSectionExpansion';

/** One button for "collapse all" and "expand all": it offers the opposite of what was last applied to the page. */
export default function SectionToggle({ className, onChange }: { className: string; onChange?: (open: boolean) => void }) {
  const { open, setAll } = useSectionExpansion();
  const next = open === false;
  const label = next ? 'Alles ausklappen' : 'Alles einklappen';
  const Icon = next ? UnfoldVertical : FoldVertical;
  return (
    <button type="button" className={className} aria-label={label} title={label}
      onClick={() => { setAll(next); onChange?.(next); }}>
      <Icon size={16} aria-hidden />
    </button>
  );
}
