import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "../../../../../lib/barrier";
import type { Project } from "../../../../../types";
import { impactApi, impactKey, type NewList, type Portfolio } from "./impactApi";
import { listHref } from "./ListPicker";
import { DayField } from "../../../../../components/DayField";

const NEW = "";

/** Adds a dated list of a portfolio from a file, then shows what changed. A stored list is never changed. */
export function AddList({ project, portfolios, onClose }: { project: Project; portfolios: Portfolio[]; onClose?: () => void }) {
  const queryClient = useQueryClient();
  const [portfolio, setPortfolio] = useState(portfolios[0]?.portfolio_id ?? NEW);
  const [name, setName] = useState("");
  const add = useMutation({
    mutationFn: impactApi.addList,
    onSuccess: async (added) => {
      await queryClient.invalidateQueries({ queryKey: impactKey });
      onClose?.();
      window.location.hash = listHref(project, "results", { portfolio: added.portfolio_id, day: added.as_of_date }, { view: "changes" });
    },
  });
  const submit = (form: FormData) => {
    const known = portfolios.find((p) => p.portfolio_id === portfolio);
    const list: NewList = { portfolio: known?.name ?? name.trim(), portfolioId: known?.portfolio_id, date: String(form.get("day")), volume: Number(form.get("volume")) * 1e6, file: form.get("file") as File };
    add.mutate(list);
  };
  return (
    <section aria-labelledby="gbi-add" className="gbi-add">
      <h2 id="gbi-add" className="aprj-sub">Add a list of bonds</h2>
      <p className="muted">A CSV or Excel file with one row per bond and the columns ISIN, Name, Issuer, Currency, Nominal and Market value EUR. Price, Coupon, Maturity, Issue size and Green label are optional. Bonds ARP does not know yet are added.</p>
      <form onSubmit={(e) => { e.preventDefault(); submit(new FormData(e.currentTarget)); }}>
        <div className="inline-fields">
          {portfolios.length > 0 && (
            <label className="field-label">Portfolio
              <select value={portfolio} onChange={(e) => setPortfolio(e.target.value)}>
                {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>)}
                <option value={NEW}>New portfolio</option>
              </select>
            </label>
          )}
          {portfolio === NEW && <label className="field-label">Name of the portfolio<input required value={name} onChange={(e) => setName(e.target.value)} /></label>}
          <label className="field-label">Holdings of<DayField name="day" required /></label>
          <label className="field-label">Whole portfolio, EUR million<input type="number" name="volume" min="0.000001" step="any" required /></label>
          <label className="field-label">File<input type="file" name="file" accept=".csv,.xlsx" required /></label>
        </div>
        {add.isError && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
        <div className="row-actions">
          <button type="submit" disabled={add.isPending} aria-busy={add.isPending}>Add list</button>
          {onClose && <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>}
        </div>
      </form>
    </section>
  );
}
