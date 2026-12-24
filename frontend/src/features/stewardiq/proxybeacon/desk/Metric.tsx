import { Icon } from "../../../../components/Icon";
import type { IconName } from "../../../../lib/icons";

/** One key figure: a small card with a label, the value and a line under it. `warn` is amber (a person must act). */
export function Metric({ label, value, note, icon, warn }: { label: string; value: string; note?: string; icon: IconName; warn?: boolean }) {
  return (
    <article className="dk-metric" data-box="card" data-warn={warn || undefined}>
      <span className="dk-metric-label"><Icon name={icon} />{label}</span>
      <strong className="dk-metric-value">{value}</strong>
      {note && <span className="dk-metric-note">{note}</span>}
    </article>
  );
}
