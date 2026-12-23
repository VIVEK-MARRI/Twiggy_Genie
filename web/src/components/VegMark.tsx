/** The mark printed on food in India: green dot for veg, brown triangle for non-veg. */
const NAMES: Record<string, string> = { veg: "Vegetarian", egg: "Contains egg", nonveg: "Non-vegetarian" };

export function VegMark({ type }: { type: string }) {
  const name = NAMES[type] ?? type;
  return (
    <svg className={`mark mark-${type}`} viewBox="0 0 16 16" role="img" aria-label={name}>
      <title>{name}</title>
      <rect x="1" y="1" width="14" height="14" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
      {type === "nonveg" ? (
        <path d="M8 4 12.2 11.6H3.8Z" fill="currentColor" />
      ) : (
        <circle cx="8" cy="8" r="3.4" fill="currentColor" />
      )}
    </svg>
  );
}
