import type { ChartSpec } from "../lib/portfolioMonitor";
import { formatEur } from "../lib/portfolioMonitor";

type Props = {
  spec: ChartSpec;
  onPin?: (spec: ChartSpec) => void;
  onSelectBar?: (label: string) => void;
  compact?: boolean;
};

export function ChartSpecRenderer({ spec, onPin, onSelectBar, compact = false }: Props) {
  const rows = spec.data ?? [];
  const yField = spec.y_field || "value";
  const xField = spec.x_field || "label";
  const maxVal = Math.max(
    1,
    ...rows.map((r) => {
      const n = Number(r[yField] ?? 0);
      return Number.isFinite(n) ? Math.abs(n) : 0;
    }),
  );

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{spec.title}</h3>
          <p className="text-xs text-slate-500">
            {[
              spec.subtitle,
              spec.as_of_date ? `As of ${spec.as_of_date}` : null,
              spec.coverage_pct != null ? `Coverage ${spec.coverage_pct.toFixed(1)}%` : null,
              `Currency: ${spec.currency}`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        {onPin && (
          <button
            type="button"
            onClick={() => onPin(spec)}
            className="rounded border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Pin to Canvas
          </button>
        )}
      </div>

      {rows.length === 0 ? (
        <div className="rounded bg-slate-50 p-6 text-center text-xs text-slate-500">
          No data matching the current selection.
        </div>
      ) : (
        <div className={compact ? "space-y-1.5" : "space-y-2"}>
          {rows.slice(0, compact ? 6 : 12).map((row, idx) => {
            const label = String(row[xField] ?? `#${idx + 1}`);
            const val = Number(row[yField] ?? 0);
            const safeVal = Number.isFinite(val) ? val : 0;
            const pct = Math.min(100, Math.max(2, (Math.abs(safeVal) / maxVal) * 100));
            const formatted =
              spec.unit === "EUR"
                ? formatEur(safeVal, true)
                : `${safeVal.toLocaleString("en-US", { maximumFractionDigits: 1 })}${spec.unit ? ` ${spec.unit}` : ""}`;
            const cumPct = row.cumulative_pct != null ? ` · ${Number(row.cumulative_pct).toFixed(1)}% cum` : "";
            return (
              <div
                key={`${label}-${idx}`}
                onClick={() => onSelectBar?.(label)}
                className={onSelectBar ? "cursor-pointer rounded p-1 hover:bg-slate-50" : ""}
              >
                <div className="mb-0.5 flex items-center justify-between text-xs">
                  <span className="truncate font-medium text-slate-800">{label}</span>
                  <span className="ml-2 shrink-0 font-mono text-slate-600">
                    {formatted}
                    {cumPct}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-teal-700 transition-all"
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}

      {spec.cli_command && (
        <div className="mt-3 rounded bg-slate-900 px-2.5 py-1.5 font-mono text-[11px] text-emerald-300">
          $ {spec.cli_command}
        </div>
      )}
    </div>
  );
}
