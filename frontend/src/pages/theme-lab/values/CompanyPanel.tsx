import { searchHref } from "../../theme-builder/address";
import { SidePanel, count } from "../../theme-builder/parts";
import { SourceQuote } from "../../theme-builder/RatingEvidence";
import { refOf, type ThemeState } from "../../theme-builder/themeApi";
import { DECIDED_BY, kindOf, valueText } from "./kinds";
import type { ClassifiedCompany, ThemeValues } from "./valuesApi";
import { fieldOf } from "./valuesLogic";

/** What kind a company is and why, with the values behind it and what is still open. */
export function CompanyPanel({ theme, company, values, onClose }: { theme: ThemeState; company: ClassifiedCompany; values: ThemeValues | undefined; onClose: () => void }) {
  const rows = (values?.rows ?? []).filter((r) => r.company_id === company.company_id && (r.status === "clear" || r.status === "doubtful"));
  const open = rows.filter((r) => r.status === "doubtful" && !r.decision).length;
  const kind = kindOf(company.kind);
  return (
    <SidePanel title={company.name} onClose={onClose}>
      <h3>{kind.name}</h3>
      <p>{company.reason}</p>
      <p className="muted">Decided by: {DECIDED_BY[company.decided_by].toLowerCase()}. Role: {company.role}.{company.activity ? ` Activity: ${company.activity}.` : ""}</p>
      {!company.final && (
        <p>{open > 0 ? `${count(open, "value", "values")} still wait${open === 1 ? "s" : ""} for a decision.` : "Something behind this kind is not reviewed yet."} <a href={searchHref(refOf(theme), "review")}>Open Review</a></p>
      )}
      <h4>The values behind it</h4>
      {rows.length === 0 && <p className="muted">The report states none of them.</p>}
      {rows.map((r) => (
        <section key={r.field_id} className="tb-item">
          <h4>{fieldOf(values, r)?.name ?? r.field_id}</h4>
          <p>{valueText(r, fieldOf(values, r))}{r.period ? `, ${r.period}` : ""}</p>
          {r.quote && <SourceQuote source={{ quote: r.quote, title: r.title ?? "Source not known", page: r.page, url: r.url }} />}
        </section>
      ))}
    </SidePanel>
  );
}
