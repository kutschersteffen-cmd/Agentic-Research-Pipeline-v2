import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { WorkButton } from "../../../../components/WorkButton";
import { deskApi, deskKeys, type LaterFiling, type MeetingProfile } from "../deskApi";
import { ruleName } from "../reviews";
import { dateText, errorDetail } from "../votes";
import { CsvButtons } from "./CsvButtons";
import { billions, laterWhat, millions, pct, signedPct, years } from "./format";
import { Metric } from "./Metric";

// The top of Research & Ballot: the company line, four key figures, the summary with the filings and the figures, the memo and the findings
// that stand on no item. Nothing here is boxed as a whole; the figures and the filings are small cards.

export function CompanyLine({ profile, meetingId, canWrite, onCommittees, onMemo, memoOpen, memoAllowed }: {
  profile: MeetingProfile; meetingId: string; canWrite: boolean; onCommittees: () => void; onMemo: () => void; memoOpen: boolean; memoAllowed: boolean;
}) {
  const sec = profile.cik ? `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${encodeURIComponent(profile.cik)}&type=DEF+14A` : null;
  return (
    <div className="dk-company-line" data-meeting={meetingId}>
      <div>
        <div className="dk-company">
          {profile.ticker && <span className="dk-ticker">{profile.ticker}</span>}
          <h2>{profile.company}</h2>
          {profile.cik && <span className="pd-quiet dk-mono">CIK {profile.cik}</span>}
        </div>
        <p className="dk-meta">
          {profile.sector && <span><Icon name="Company" />{profile.sector}</span>}
          {profile.meeting_date && <span><Icon name="Date" />Meeting {dateText(profile.meeting_date)}</span>}
          {profile.record_date && <span>Record date {dateText(profile.record_date)}</span>}
          {sec && <a href={sec} target="_blank" rel="noreferrer">SEC EDGAR<Icon name="Open elsewhere" /></a>}
        </p>
      </div>
      <div className="dk-company-actions">
        <button type="button" className="secondary" onClick={onCommittees}><Icon name="Committee" />Committees</button>
        <CsvButtons only="copy" />
        {memoAllowed && <button type="button" onClick={onMemo} aria-pressed={memoOpen}><Icon name="Report" />Generate research memo</button>}
        {!canWrite && <span className="pd-quiet">You can read this research. Rating it needs the analyst role.</span>}
      </div>
    </div>
  );
}

const NF = "Not found";

export function KeyFigures({ profile }: { profile: MeetingProfile }) {
  const k = profile.key_figures;
  return (
    <div className="dk-metrics" aria-label="Key figures">
      <Metric icon="Team" label="Board independence" value={pct(k.independence_pct)} note={k.women_pct != null ? `Women: ${pct(k.women_pct)}` : `Women: ${NF.toLowerCase()}`} warn={k.independence_pct == null} />
      <Metric
        icon="Finance" label="CEO pay" value={millions(k.ceo_pay)} warn={k.ceo_pay == null}
        note={`${k.ceo_pay_change_pct != null ? `${signedPct(k.ceo_pay_change_pct)} YoY` : ""}${k.ceo_pay_change_pct != null && k.ceo_pay_ratio != null ? " · " : ""}${k.ceo_pay_ratio != null ? `Pay ratio ${k.ceo_pay_ratio}:1` : ""}` || undefined}
      />
      <Metric
        icon="Person" label="Chair and CEO" value={k.chair_ceo_combined == null ? NF : k.chair_ceo_combined ? "Combined" : "Separate"} warn={k.chair_ceo_combined == null}
        note={k.prior_say_on_pay_support_pct != null ? `Say-on-pay last year: ${pct(k.prior_say_on_pay_support_pct)}` : undefined}
      />
      <Metric
        icon="Auditor" label="Auditor" value={k.auditor_tenure_years != null ? years(k.auditor_tenure_years) : NF} warn={k.auditor_tenure_years == null}
        note={`${k.auditor ?? "Auditor not found"}${k.non_audit_fee_pct != null ? ` · Non-audit ${pct(k.non_audit_fee_pct)}` : ""}`}
      />
    </div>
  );
}

export function Summary({ profile, meetingId, canWrite }: { profile: MeetingProfile; meetingId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: deskKeys.profile(meetingId) });
  const later = profile.later_filings;
  const proxyDate = profile.filings.find((f) => f.form === "DEF 14A")?.filed_at ?? null;
  const look = useMutation({ mutationFn: () => deskApi.laterFilings(meetingId), onSuccess: refresh });
  return (
    <section className="dk-summary" aria-label="Governance and financial summary from the filings">
      <div className="dk-head"><h2><Icon name="Report" />Governance and financial summary from the filings</h2></div>
      <p className="dk-summary-text">{profile.summary ?? "No summary yet. It is written when the filings are loaded and their figures are read."}</p>
      {(profile.filings.length > 0 || later.length > 0) && (
        <div className="dk-filings">
          {profile.filings.map((f, i) => (
            <article key={`${f.form}-${i}`} className="dk-filing" data-box="card">
              <div className="dk-filing-head"><span className="dk-ticker">SEC {f.form}</span><span className="pd-quiet dk-mono">{f.filed_at ? dateText(f.filed_at) : ""}</span></div>
              <div>{f.title ?? f.form}</div>
              {f.url && <a href={f.url} target="_blank" rel="noreferrer">Open filing<Icon name="Open elsewhere" /></a>}
            </article>
          ))}
          {later.map((f) => <LaterCard key={f.accession} filing={f} meetingId={meetingId} canWrite={canWrite} proxyDate={proxyDate} />)}
        </div>
      )}
      {canWrite && (
        <p className="dk-later-look">
          <WorkButton className="link-button" onClick={async () => { await look.mutateAsync().catch(() => undefined); }}>Look for later filings</WorkButton>
          {look.isError && <span className="error-text" role="alert"> {errorDetail(look.error)}</span>}
        </p>
      )}
      <Figures profile={profile} />
    </section>
  );
}

/** A filing made after the proxy statement: amber until a person has read it. */
function LaterCard({ filing, meetingId, canWrite, proxyDate }: { filing: LaterFiling; meetingId: string; canWrite: boolean; proxyDate: string | null }) {
  const qc = useQueryClient();
  const check = useMutation({ mutationFn: () => deskApi.checkLater(meetingId, filing.accession, true), onSuccess: () => qc.invalidateQueries({ queryKey: deskKeys.profile(meetingId) }) });
  return (
    <article className="dk-filing dk-later" data-box="card" data-checked={filing.checked || undefined}>
      <div className="dk-filing-head"><span className="dk-ticker">SEC {filing.form}</span><span className="pd-quiet dk-mono">{dateText(filing.filed_at)}</span></div>
      <div>{laterWhat(filing.form, filing.items)}{proxyDate ? `, filed after the proxy statement of ${dateText(proxyDate)}` : ""}. Read it before you recommend.</div>
      <div className="dk-later-row">
        {filing.url && <a href={filing.url} target="_blank" rel="noreferrer">Open filing<Icon name="Open elsewhere" /></a>}
        {filing.checked
          ? <span className="dk-good"><Icon name="Done" />Checked by {filing.checked_by}{filing.checked_at ? `, ${dateText(filing.checked_at)}` : ""}</span>
          : canWrite && <button type="button" className="secondary" disabled={check.isPending} aria-busy={check.isPending} onClick={() => check.mutate()}>Mark as checked</button>}
        {check.isError && <span className="error-text" role="alert">{errorDetail(check.error)}</span>}
      </div>
    </article>
  );
}

function Figures({ profile }: { profile: MeetingProfile }) {
  const f = profile.figures;
  if (!f) return null;
  const cell = (label: string, value: string) => <div key={label}><span className="pd-quiet">{label}</span><strong>{value}</strong></div>;
  const change = (v: number | null, c: number | null) => `${billions(v)}${c != null ? ` (${signedPct(c)})` : ""}`;
  return (
    <div className="dk-strip" aria-label="Financial figures">
      <span className="dk-strip-head"><Icon name="Market" />10-K / 10-Q financials{f.fiscal_year ? ` (${f.fiscal_year})` : ""}</span>
      {cell("Revenue (10-K)", change(f.revenue, f.revenue_change_pct))}
      {cell("Operating income", billions(f.operating_income))}
      {cell("Net income", billions(f.net_income))}
      {f.quarter && cell(`Revenue, ${f.quarter.label.replace(/^Q/, "q")}`, change(f.quarter.revenue, f.quarter.revenue_change_pct))}
      {cell("1Y TSR", pct(f.tsr_pct))}
      {cell("Peer group TSR", pct(f.peer_tsr_pct))}
    </div>
  );
}

export function Memo({ meetingId, version, onClose }: { meetingId: string; version: number | null; onClose: () => void }) {
  const memo = useQuery({ queryKey: deskKeys.memo(meetingId, version), queryFn: () => deskApi.memo(meetingId, version) });
  const top = useRef<HTMLElement>(null);
  useEffect(() => { top.current?.scrollIntoView?.({ block: "nearest" }); }, []); // it opens below the key figures: bring it into view
  return (
    <section className="dk-memo" aria-label="Proxy research memo" ref={top}>
      <div className="dk-head"><h2><Icon name="Report" />Proxy research memo</h2><button type="button" className="secondary" onClick={onClose}>Close</button></div>
      {memo.isPending && <p className="pd-quiet loading">Writing the memo…</p>}
      {memo.isError && <p className="error-text" role="alert">The memo could not be written: {errorDetail(memo.error)}</p>}
      {memo.data && <pre className="dk-memo-text">{memo.data}</pre>}
    </section>
  );
}

type Finding = { rule_id?: string; kind: string; reason?: string; persons?: string[]; missing?: string[]; meeting_id?: string | null };

/** Findings that no ballot item carries, and those kept from an earlier meeting for the next election. */
export function Findings({ profile, names }: { profile: MeetingProfile; names: Map<string, string> }) {
  const rows = [...profile.unplaced.map((f) => ({ f: f as Finding, kept: false })), ...profile.kept.map((f) => ({ f: f as Finding, kept: true }))];
  if (rows.length === 0) return null;
  return (
    <section className="dk-findings" aria-label="Findings without a ballot item">
      <div className="dk-head"><h2><Icon name="Alert" />Findings without a ballot item</h2></div>
      <ul>
        {rows.map(({ f, kept }, i) => (
          <li key={`${f.rule_id}-${i}`}>
            <b>{f.rule_id ? names.get(f.rule_id) ?? ruleName(f.rule_id) : "Finding"}</b>
            {f.persons?.length ? <>: {f.persons.join(", ")}</> : null}. {f.reason}{kept && <span className="pd-quiet"> (from an earlier meeting)</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
