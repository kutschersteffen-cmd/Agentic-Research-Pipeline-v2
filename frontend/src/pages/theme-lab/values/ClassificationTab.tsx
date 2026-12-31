import "../themeLab.css";
import { useState } from "react";
import { PAGES, searchHref } from "../../theme-builder/address";
import { Failure, Loading, Note, StepPage, count, usePick, useRights } from "../../theme-builder/parts";
import { refOf, type ThemeState } from "../../theme-builder/themeApi";
import type { TabProps } from "../tabs";
import { RevenueAgainstInvestment, StatedBars } from "./Charts";
import { CompanyPanel } from "./CompanyPanel";
import { COLUMNS, KINDS } from "./kinds";
import { KindFlow } from "./KindFlow";
import { NotRead } from "./NotRead";
import { Rules } from "./Rules";
import { ValueHeat } from "./ValueHeat";
import { useClassification, useValues, type Classification } from "./valuesApi";

/** What kind of company each one of the list is, from the values the reports state. */
export function ClassificationTab({ theme }: TabProps) {
  const ref = refOf(theme);
  const cls = useClassification(ref), values = useValues(ref);
  return (
    <StepPage title={PAGES[2][1]} theme={theme} question="What kind of companies did we find?">
      <Failure of={cls.error ?? values.error} />
      {(cls.isPending || values.isPending) && <Loading />}
      {cls.data && values.data && (cls.data.state === "off" && cls.data.companies.length === 0
        ? <NotRead theme={theme} released={values.data.schema_version !== null} />
        : <Kinds theme={theme} view={cls.data} values={values.data} />)}
    </StepPage>
  );
}

function Kinds({ theme, view, values }: { theme: ThemeState; view: Classification; values: NonNullable<ReturnType<typeof useValues>["data"]> }) {
  const { canEdit } = useRights();
  const editable = canEdit && (theme.ratings.state === "draft" || theme.ratings.state === "sent_back");
  const [kind, setKind] = useState<string | null>(null);
  const { picked, pick, close } = usePick<string>();
  const all = view.companies, shown = kind ? all.filter((c) => c.kind === kind) : all;
  const stated = kind ? Object.fromEntries(COLUMNS.map((c) => [c.id, shown.filter((x) => x[c.id] !== null).length])) : view.stated;
  const company = picked ? all.find((c) => c.company_id === picked) : undefined;
  return (
    <div className="tl-kinds-page">
      {view.preliminary > 0
        ? <Note tone="warn" action={<a className="button-link secondary" href={searchHref(refOf(theme), "review")}>Open Review</a>}>Preliminary. {view.preliminary} of {count(all.length, "company", "companies")} still {view.preliminary === 1 ? "has" : "have"} something to review. This page changes with every value you approve, correct or reject.</Note>
        : <p><strong>Final.</strong> Every value behind this page is reviewed.</p>}
      <div className="tl-kinds" role="group" aria-label="Kinds of company">
        {KINDS.map((k) => {
          const n = all.filter((c) => c.kind === k.id).length;
          return (
            <button key={k.id} type="button" className="tl-kind" aria-pressed={kind === k.id} onClick={() => setKind(kind === k.id ? null : k.id)}>
              <span className="tl-swatch" style={{ background: `var(--c${k.color})` }} aria-hidden="true" />
              <span>{k.name}</span><b>{n}</b><small>{k.line}</small>
            </button>
          );
        })}
      </div>
      <h2>From role to stage</h2>
      <KindFlow companies={shown} />
      <h2>Values by company</h2>
      <ValueHeat companies={shown} picked={picked} onPick={pick} />
      <h2>Revenue against investment</h2>
      <RevenueAgainstInvestment companies={shown} />
      <h2>How many companies state each value</h2>
      <StatedBars stated={stated} total={shown.length} />
      <h2>The rules</h2>
      <Rules theme={theme} limits={view.limits} editable={editable} />
      {company && <CompanyPanel key={picked} theme={theme} company={company} values={values} onClose={close} />}
    </div>
  );
}
