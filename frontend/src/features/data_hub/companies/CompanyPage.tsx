import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { SourcePanel } from "../../../components/SourcePanel";
import { api } from "../../../api/client";
import { useContextSelection, useShowSource, type PanelSelection } from "../../../lib/contextPanel";
import { useReportScreenTitle } from "../../../lib/screenTitle";
import type { S } from "../../../types";
import { Dossier } from "../../stewardiq/Issuer360Dossier";
import { CompanyData } from "./CompanyData";
import { CompanyOverview } from "./CompanyOverview";
import { CompanyTransition } from "./CompanyTransition";
import { COMPANY_TABS, type CompanyTab } from "./companyTabs";
import { useCompanyRatings, useLedgerTab, useStoredFiles } from "./companyQueries";
import { filingText, pctText, storedText, valueText, webUrl } from "./ledgerFormat";

/** What a page asks the context panel's `Source` tab to show. */
export type OpenSource = (source: { title: string; detail?: string; node: (close: () => void) => ReactNode }) => void;

const money = (m: S["Money"] | null | undefined) => (m ? valueText(m.value, m.unit) : "");
const stored = (m: S["Money"] | null | undefined) => (m ? storedText(m.value, m.unit) : undefined);

/** The company's latest filing in the panel: the stored file when there is one, else the link the filing came from. */
function FilingSource({ head, onClose }: { head: S["LedgerHead"]; onClose: () => void }) {
  const filing = head.latest_filing!;
  const files = useStoredFiles(head.id);
  const file = files.data?.find((f) => f.doc_type === filing.doc_type);
  const url = webUrl(filing.source_url);
  if (file) {
    const src = api.documentRawUrl(head.id, file.doc_type, file.filename);
    return <SourcePanel inPanel source={{ title: filingText(filing), src }} onClose={onClose} />;
  }
  return (
    <div>
      {files.isPending && <p className="muted" role="status">Loading…</p>}
      {files.isSuccess && <p className="muted">The filing is not stored as a file.</p>}
      {url && <p><a href={url} target="_blank" rel="noopener noreferrer">Open the filing ↗</a></p>}
    </div>
  );
}

/** `#/companies/<ref>/<tab>` (spec research-workbench, slice 3): the company's name, its key figures and four tabs, each a route. The name
 * is on the page once, in the `h1`; whatever is clicked for its source opens in the context panel. */
export function CompanyPage({ companyRef, tab }: { companyRef: string; tab: CompanyTab }) {
  const ledger = useLedgerTab(companyRef, "profile");
  const head = ledger.data?.head;
  const ratings = useCompanyRatings(head);
  useReportScreenTitle(head?.name ?? null);

  const [source, setSource] = useState<Parameters<OpenSource>[0] | null>(null);
  const showSource = useShowSource();
  const openSource = useCallback<OpenSource>((s) => { setSource(s); showSource(); }, [showSource]);
  const selection = useMemo<PanelSelection | null>(() => {
    const close = () => setSource(null);
    return source && { title: source.title, detail: source.detail, clearOnEscape: close, tabs: { source: source.node(close) } };
  }, [source]);
  useContextSelection(selection);
  useEffect(() => setSource(null), [tab]);

  if (ledger.isError) {
    const missing = ledger.error.message.startsWith("404");
    return (
      <div className="page wb-page">
        <header className="page-bar"><h1>Company</h1></header>
        <p className="error-text" role="alert">{missing ? "Company not found." : ledger.error.message} <a href="#/companies">Back to the company list</a></p>
      </div>
    );
  }
  if (!head) return <div className="page wb-page"><header className="page-bar" /><p className="muted" role="status">Loading…</p></div>;

  const filing = head.latest_filing;
  const onSource = filing ? () => openSource({ title: filingText(filing), detail: head.name, node: (close) => <FilingSource head={head} onClose={close} /> }) : undefined;
  const top = ratings.data?.[0];
  return (
    <div className="page wb-page">
      <header className="page-bar">
        <h1>{head.name}</h1>
      </header>
      <div className="page-sub">
        <p className="page-what">{[head.ticker, head.sector, head.country].filter(Boolean).join(" · ")}</p>
        <p className="scr-actions"><a href={`#/reports?report=company&company=${encodeURIComponent(head.id)}`}>Export report</a></p>
      </div>
      <KeyFigures figures={[
        { label: "Revenue", value: money(head.revenue), title: stored(head.revenue), onSource },
        { label: "Capex", value: money(head.capex), title: stored(head.capex), onSource },
        { label: "Capex %", value: head.capex_pct != null ? pctText(head.capex_pct) : "", onSource },
        { label: "R&D %", value: head.rnd_pct != null ? pctText(head.rnd_pct) : "", onSource },
        { label: "Rating", value: top ? top.letter : "" },
      ]} />
      <nav className="co-tabs" role="tablist" aria-label="Company">
        {COMPANY_TABS.map(([id, label]) => (
          <a key={id} role="tab" aria-selected={id === tab} href={`#/companies/${encodeURIComponent(companyRef)}/${id}`}>{label}</a>
        ))}
      </nav>
      {tab === "overview" && <CompanyOverview head={head} />}
      {tab === "data" && <CompanyData head={head} companyRef={companyRef} />}
      {tab === "transition" && <CompanyTransition head={head} openSource={openSource} />}
      {tab === "stewardship" && (
        <>
          <p><a href="#/proxybeacon">Open in ProxyBeacon</a></p>
          <Dossier cuuid={head.id} bare />
        </>
      )}
    </div>
  );
}
