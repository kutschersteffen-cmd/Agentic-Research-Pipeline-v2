/** The mentions of the last scans as a small line, in a table cell. */
export function Sparkline({ counts }: { counts: number[] }) {
  const W = 72;
  const H = 18;
  const max = Math.max(1, ...counts);
  const points = counts.map((n, i) => `${counts.length < 2 ? W / 2 : 2 + (i * (W - 4)) / (counts.length - 1)},${H - 2 - (n / max) * (H - 4)}`).join(" ");
  return (
    <svg className="sparkline" width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}
