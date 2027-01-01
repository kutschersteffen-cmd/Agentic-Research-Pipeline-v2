import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { CompanyLogo } from "../../../components/ui/CompanyLogo";
import { SourcePanel } from "../../../components/SourcePanel";
import { api } from "../../../api/client";
import { useContextSelection, useShowPanel, useShowSource, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { useReportScreenTitle } from "../../../lib/screenTitle";
import { countryName } from "../../../lib/country";
import type { S } from "../../../types";
import { CompanyFilings } from "./CompanyFilings";
import { CompanyLedger } from "./CompanyLedger";
import { CompanyOverview } from "./CompanyOverview";
import { CompanyStewardship } from "./CompanyStewardship";
import { CompanyTransition } from "./CompanyTransition";
import { ExportFactSheet } from "./ExportFactSheet";
import { ExportStewardship } from "./ExportStewardship";
import { ExtractMissing, type GapId } from "./ExtractMissing";
import { LogContact } from "./LogContact";
import { StartEngagement } from "./StartEngagement";
import { PageIcon } from "../../../components/Icon";
import { UseInRfp } from "./UseInRfp";
import { COMPANY_TABS, type CompanyTab } from "./companyTabs";
import { useLedgerTab, useStoredFiles } from "./companyQueries";
import { filingText, webUrl } from "./ledgerFormat";
import { LoadError } from "../../../components/LoadError";

/** What a page asks the context panel to show: in the `Source` tab, or in a tab named `pane`. */
export type OpenSource = (source: { title: string; detail?: string; pane?: string; node: (close: () => void) => ReactNode; /** The buttons under the content, always in view. */ foot?: ReactNode; /** Which row of the page it belongs to. */ id?: string }) => void;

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
      {files.isPending && <p className="muted loading" role="status">Loading…</p>}
      {files.isSuccess && <p className="muted">The filing is not stored as a file.</p>}
      {url && <p><a href={url} target="_blank" rel="noopener noreferrer">Open the filing</a></p>}
    </div>
  );
}

type Action = "engage" | "log" | "extract" | "factSheet" | "export" | "rfp";
const ACTIONS: [id: Action, label: string, pane: string][] = [["log", "Log contact", "Contact"], ["engage", "Start engagement", "Engagement"], ["factSheet", "Export fact sheet", "File"], ["export", "Export", "File"], ["extract", "Extract missing values", "Values"], ["rfp", "Use in RFP Q&A", "RFP"]];
/** Every tab starts with the same two buttons and its export; Stewardship exports its page, the other tabs the fact sheet. */
const isOn = (action: Action, tab: CompanyTab) => action === "engage" || action === "log" || (action === "rfp" || action === "export") === (tab === "stewardship");

/** `#/companies/<ref>/<tab>` (spec company-page): the company's name and five tabs, each a route. The name
 * is on the page once, in the `h1`; whatever is clicked for its source opens in the context panel. */
export function CompanyPage({ companyRef, tab }: { companyRef: string; tab: CompanyTab }) {
  const ledger = useLedgerTab(companyRef, "profile");
  const head = ledger.data?.head;
  useReportScreenTitle(head?.name ?? null);

  const [source, setSource] = useState<Parameters<OpenSource>[0] | null>(null);
  const [action, setAction] = useState<Action | null>(null);
  const [onlyGap, setOnlyGap] = useState<GapId>(); // the one value a link asked to extract
  const showSource = useShowSource();
  const showPanel = useShowPanel();
  const me = useMe();
  const openSource = useCallback<OpenSource>((s) => { setAction(null); setSource(s); if (s.pane) showPanel(); else showSource(); }, [showPanel, showSource]);
  const openAction = (a: Action, gap?: GapId) => { setSource(null); setAction(a); setOnlyGap(gap); showPanel(); };
  const [companyId, name] = [head?.id, head?.name];
  const selection = useMemo<PanelSelection | null>(() => {
    if (action && companyId && name) {
      const done = () => setAction(null);
      const onStarted = () => { done(); window.location.hash = `#/companies/${encodeURIComponent(companyRef)}/stewardship`; };
      const [, title, pane] = ACTIONS.find(([id]) => id === action)!;
      const content = {
        engage: <StartEngagement companyId={companyId} onStarted={onStarted} onCancel={done} />,
        log: <LogContact companyRef={companyRef} companyId={companyId} onClose={done} />,
        extract: <ExtractMissing key={onlyGap} companyId={companyId} only={onlyGap} onCancel={done} />,
        factSheet: <ExportFactSheet companyId={companyId} name={name} onCancel={done} />,
        rfp: <UseInRfp companyId={companyId} onCancel={done} />,
        export: <ExportStewardship companyId={companyId} name={name} onCancel={done} />,
      }[action];
      return { title, detail: name, clearOnEscape: done, panes: [{ id: action, label: pane, content }], tabs: {} };
    }
    const close = () => setSource(null);
    if (!source) return null;
    const { title, detail, pane, node, foot } = source;
    const content = node(close);
    return { title, detail, clearOnEscape: close, actions: foot, actionsAtFoot: true, ...(pane ? { panes: [{ id: pane, label: pane, content }], tabs: {} } : { tabs: { source: content } }) };
  }, [action, companyId, companyRef, name, onlyGap, source]);
  useContextSelection(selection);
  useEffect(() => { setSource(null); setAction(null); }, [tab]);

  if (ledger.isError) {
    const missing = ledger.error.message.startsWith("404");
    return (
      <div className="page wb-page">
        <header className="page-bar"><h1>Company</h1></header>
        {missing ? <p className="error-text" role="alert">Company not found.</p> : <LoadError what="The company" error={ledger.error} />}
        <p><a href="#/companies">Back to the company list</a></p>
      </div>
    );
  }
  if (!head) return <div className="page wb-page"><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></div>;

  const mayAct = !!me && me.role !== "viewer";
  const onExtract = mayAct ? (gap: GapId) => openAction("extract", gap) : undefined;
  const filing = head.latest_filing;
  const onFiling = filing ? () => openSource({ title: filingText(filing), detail: head.name, node: (close) => <FilingSource head={head} onClose={close} /> }) : undefined;
  return (
    <div className="page wb-page">
      <header className="page-bar">
        <CompanyLogo company={head.id} name={head.name} size="page" />
        <h1>{head.name}</h1>
      </header>
      <div className="page-sub co-sub">
        <p className="page-what facts">{[head.sector, countryName(head.country), head.ticker, head.identifiers.find((i) => i.scheme === "ISIN")?.value].filter(Boolean).map((t) => <span key={t}>{t}</span>)}</p>
        {mayAct && (
          <div className="scr-actions">
            {ACTIONS.filter(([id]) => isOn(id, tab)).map(([id, label]) => <button key={id} type="button" className={id === "log" && tab === "stewardship" ? "co-primary" : "secondary"} aria-pressed={action === id} onClick={() => openAction(id)}><PageIcon page={label} />{label}</button>)}
          </div>
        )}
      </div>
      <nav className="tabs" role="tablist" aria-label="Company">
        {COMPANY_TABS.map(([id, label]) => (
          <a key={id} role="tab" aria-selected={id === tab} href={`#/companies/${encodeURIComponent(companyRef)}/${id}`}><PageIcon page={label} />{label}</a>
        ))}
      </nav>
      {tab === "overview" && <CompanyOverview head={head} onFiling={onFiling} onExtract={onExtract} openSource={openSource} />}
      {tab === "ledger" && <CompanyLedger head={head} onExtract={onExtract} openSource={openSource} openId={source?.id} />}
      {tab === "filings" && <CompanyFilings head={head} />}
      {tab === "transition" && <CompanyTransition head={head} openSource={openSource} />}
      {tab === "stewardship" && <CompanyStewardship companyRef={companyRef} companyId={head.id} mayAct={mayAct} openSource={openSource} />}
    </div>
  );
}
