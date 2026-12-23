import type { SetupDraft } from "../setupDraft";

/** Setup, section Comparison: how many earlier years Results shows beside the newest. */
export function PriorYearsPart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  return (
    <>
      <label className="field-label aprj-add-kind">
        Prior years
        <select value={draft.own.prior_years} disabled={disabled} onChange={(e) => draft.editOwn({ prior_years: Number(e.target.value) })}>
          {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <p className="muted">A company is compared with its sector as ARP has it. A sector median needs at least three companies with an approved value.</p>
    </>
  );
}
