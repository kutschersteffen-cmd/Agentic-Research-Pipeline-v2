import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import type { S } from "../../../types";
import { NOT_SET, STYLES, type Style } from "./labels";
import { allPortfolioReads, patchPortfolio } from "./queries";
import { Icon } from "../../../components/Icon";
import { failedLine } from "../../../lib/storing";

/** The name and the labels of a portfolio. */
export function DetailsPanel({ portfolio, onClose }: { portfolio: S["PortfolioPositions"]; onClose: () => void }) {
  const [name, setName] = useState(portfolio.name);
  const [legalEntity, setLegalEntity] = useState(portfolio.legal_entity ?? "");
  const [style, setStyle] = useState(portfolio.style ?? "");
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () => patchPortfolio(portfolio.portfolio_id, { name: name.trim(), legal_entity: legalEntity.trim() || null, style: (style || null) as Style | null }),
    onSuccess: () => queryClient.invalidateQueries(allPortfolioReads),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <SidePanel title="Edit details" tab="Details" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit} onChange={() => save.reset()}>
        <label className="wg-field">Name<input type="text" value={name} required onChange={(e) => setName(e.target.value)} /></label>
        <label className="wg-field">Legal entity<input type="text" value={legalEntity} onChange={(e) => setLegalEntity(e.target.value)} /></label>
        <label className="wg-field">Style
          <select value={style} onChange={(e) => setStyle(e.target.value)}>
            <option value="">{NOT_SET}</option>
            {STYLES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </label>
        <button type="submit" className="wg-done" disabled={save.isPending || !name.trim()} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        {save.isSuccess && <p role="status">Saved.</p>}
        {save.isError && <p className="error-text" role="alert">{failedLine(save.error, (e) => `The details were not saved. ${detailOf(e)}`)}</p>}
      </form>
    </SidePanel>
  );
}
