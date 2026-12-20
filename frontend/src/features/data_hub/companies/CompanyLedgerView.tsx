import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { DataHubHead } from "../../../components/DataHubHead";
import { InspectorModal } from "../../../components/InspectorModal";
import { StepTabs } from "../../../components/StepTabs";
import { useFactTrailSource } from "../../../pages/company/useFactTrailSource";
import type { FactCitation, FactTrail, S } from "../../../types";
import { CLIMATE_FRAMEWORK, assessApi, companyScreenHref, issuerRef } from "../../../lib/frameworkAssess";
import { companyLedger } from "./api";
import { LedgerBody } from "./LedgerTabs";
import { LEDGER_TABS, ledgerHref, filingText, pctText, valueText, webUrl, type LedgerTab } from "./ledgerFormat";
import "./ledger.css";

const shownId = (i: { scheme: string }) => i.scheme !== "USER" && i.scheme !== "UNIVERSE";

type Head = S["LedgerHead"];
const LEDGER_STALE_MS = 60_000; // a ledger is point-in-time data: switching back to a tab does not refetch it
type Figure = "revenue" | "capex" | "rnd";
const FIGURES: [Figure, string, "capex_pct" | "rnd_pct" | null][] = [["revenue", "Revenue", null], ["capex", "Capex", "capex_pct"], ["rnd", "R&D", "rnd_pct"]];

/** One company's ledger: the head with its three figures, the ten tabs, and the fact trail of a clicked value. `bare` (the company
 * page's Data tab, spec research-workbench slice 3): no head and no company name, the ten tabs as filter chips above the tab's body. */
export function CompanyLedgerView({ companyRef, tab, onTab, bare }: {
  companyRef: string;
  tab: LedgerTab;
  onTab: (t: LedgerTab) => void;
  bare?: boolean;
}) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["ledger", companyRef, tab],
    queryFn: () => companyLedger(companyRef, tab),
    placeholderData: keepPreviousData, // parents remount this view per company, so the previous data is the same company's
    staleTime: LEDGER_STALE_MS,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const [trail, setTrail] = useState<FactTrail | null>(null);
  const [trailError, setTrailError] = useState("");
  const [viewer, setViewer] = useState<{ title: string; src: string } | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (selected == null) return;
    let live = true;
    setTrail(null);
    setTrailError("");
    api.getFactTrail(selected).then((t) => live && setTrail(t), (err: Error) => live && setTrailError(err.message));
    return () => {
      live = false;
    };
  }, [selected]);

  function openFact(factId: number, el: HTMLElement) {
    opener.current = el;
    setSelected(factId);
    showTrail();
  }
  function closeTrail() {
    setSelected(null);
    opener.current?.focus();
  }

  /** A head figure has no fact id of its own: its fact is the same-year value in the Trends tab. */
  async function openFigure(kind: Figure, fy: number, el: HTMLElement) {
    try {
      const trends = await qc.fetchQuery({ queryKey: ["ledger", companyRef, "trends"], queryFn: () => companyLedger(companyRef, "trends"), staleTime: LEDGER_STALE_MS });
      const row = (trends.content as S["TrendsContent"]).series[kind]?.find((r) => r?.fy === fy);
      if (row) openFact(row.fact_id, el);
      else setTrailError("This value has no fact trail.");
    } catch (err) {
      setTrailError((err as Error).message);
    }
  }

  function openCitation(c: FactCitation) {
    setTrailError("");
    if (c.source_filename) {
      setViewer({
        title: `${c.title}${c.page != null ? ` — p. ${c.page}` : ""}`,
        src: `${api.documentRawUrl(c.company_id, c.doc_type, c.source_filename)}${c.page != null ? `#page=${c.page}` : ""}`,
      });
    } else if (webUrl(c.source_url)) {
      window.open(c.source_url ?? "", "_blank", "noopener");
    } else {
      setTrailError(`“${c.title}” has no stored file to open.`);
    }
  }

  const showTrail = useFactTrailSource(selected, trail, trailError, closeTrail, openCitation);

  if (q.isError) {
    const missing = q.error.message.startsWith("404");
    return (
      <>
        {!bare && <PlainHead title={missing ? "Company not found" : "Company"} />}
        <p className="error-text" role="alert">{missing ? "Company not found." : q.error.message} <a href="#/companies">Back to the company list</a></p>
      </>
    );
  }
  if (!q.data) {
    return (
      <>
        {!bare && <PlainHead title="Company" />}
        <p className="muted" role="status">Loading…</p>
      </>
    );
  }
  const { head } = q.data;

  const body = (
    <>
      {trailError && selected == null && <p className="error-text" role="alert">{trailError}</p>}
      <div role="tabpanel" className="ledger-panel" aria-busy={q.isPlaceholderData}>
        <LedgerBody data={q.data} onFact={openFact} />
      </div>
      {viewer && <InspectorModal title={viewer.title} src={viewer.src} onClose={() => setViewer(null)} />}
    </>
  );
  if (bare) {
    return (
      <div className="ledger">
        <div className="wb-chips" role="group" aria-label="Ledger section">
          {LEDGER_TABS.map((t) => (
            <button key={t.id} type="button" className="wb-chip-button" aria-pressed={t.id === tab} onClick={() => onTab(t.id)}>{t.label}</button>
          ))}
        </div>
        {body}
      </div>
    );
  }

  return (
    <>
      <DataHubHead title={head.name} crumbs={[["Companies", "#/companies"], [head.name]]} aside={<HeadLinks head={head} />} />
      <div className="ledger">
        <header className="ledger-head">
          <p className="muted mono">{[head.ticker, head.sector, head.country, head.latest_filing && filingText(head.latest_filing)].filter(Boolean).join(" · ")}</p>
          {/* USER (the id from the user's own list) and UNIVERSE (a saved universe's internal ref) are left out, as in Argus step 1 */}
          {head.identifiers.some(shownId) && (
            <p className="muted ledger-ids">
              {head.identifiers.filter(shownId).map((i) => <span key={`${i.scheme}:${i.value}`}>{i.scheme} <span className="mono">{i.value}</span></span>)}
            </p>
          )}
          {head.parent && <p className="muted">Part of <a href={ledgerHref(head.parent.id)}>{head.parent.name}</a></p>}
          <dl className="ledger-figures">
            {FIGURES.map(([kind, label, pct]) => {
              const money = head[kind];
              const share = pct ? head[pct] : null;
              return (
                <div key={kind}>
                  <dt>{label}</dt>
                  <dd>
                    {money ? <button type="button" className="link-button mono" onClick={(e) => openFigure(kind, money.fy, e.currentTarget)}>{valueText(money.value, money.unit)}</button> : "—"}
                    {money && <small className="muted"> FY{money.fy}</small>}
                    {share != null && <small className="muted mono"> {pctText(share)}</small>}
                  </dd>
                </div>
              );
            })}
          </dl>
        </header>
        <StepTabs label="Company ledger sections" tabs={LEDGER_TABS} active={tab} onSelect={(id) => onTab(id as LedgerTab)} />
        {body}
      </div>
    </>
  );
}

/** The head of a ledger page that has no company to name yet: loading, or not found. */
const PlainHead = ({ title }: { title: string }) => <DataHubHead title={title} crumbs={[["Companies", "#/companies"], [title]]} />;

function HeadLinks({ head }: { head: Head }) {
  const filing = webUrl(head.latest_filing?.source_url);
  const ref = issuerRef(head.id, head.identifiers.find((i) => i.scheme === "ISIN")?.value);
  // the link shows only when the Climate transition framework has this company; one cheap list serves every ledger page
  const refs = useQuery({ queryKey: ["framework-company-refs", CLIMATE_FRAMEWORK], queryFn: () => assessApi.companyRefs(CLIMATE_FRAMEWORK), staleTime: 60_000, retry: false });
  return (
    <span className="ledger-links">
      {refs.data?.includes(ref) && <a href={companyScreenHref(ref, CLIMATE_FRAMEWORK)}>Open in Design Studio</a>}
      {filing && <a className="ledger-filing" href={filing} target="_blank" rel="noopener noreferrer">Filing ↗</a>}
      <a href={`${ledgerHref(head.id)}/facts`}>All facts</a>
    </span>
  );
}
