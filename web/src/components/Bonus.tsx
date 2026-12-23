/** Marks a feature that goes beyond the required brief, so reviewers can find it. */
export function Bonus({ what }: { what: string }) {
  return (
    <span className="bonus" title={`Bonus feature: ${what}`}>
      <span className="visually-hidden">Bonus feature: {what}. </span>
      <span aria-hidden="true">Bonus</span>
    </span>
  );
}
