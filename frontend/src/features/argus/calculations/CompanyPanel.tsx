import { useMemo } from "react";
import { useContextSelection, type PanelSelection } from "../../../lib/contextPanel";
import { CasePanel, type Args } from "./CasePanel";

/** A company's calculated value in the right panel: the value, its working, its state, the inputs it was made from and its case. */
export function useCompanyPanel({ project, calc, companyId, name, year, result, ways, title, canEdit }: Args) {
  const selection = useMemo<PanelSelection | null>(() => {
    if (!name || !companyId) return null;
    return {
      title: name, detail: title, tabs: {},
      panes: [{
        id: "value", label: "Value",
        content: !result || !calc ? <p className="muted loading" role="status">Loading…</p>
          : <CasePanel key={`${companyId}/${year}`} {...{ project, calc, companyId, name, year, result, ways, canEdit }} />,
      }],
    };
  }, [project, calc, companyId, name, year, result, ways, title, canEdit]);
  useContextSelection(selection);
}
