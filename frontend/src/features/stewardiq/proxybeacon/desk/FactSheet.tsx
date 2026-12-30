import type { ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { WorkButton } from "../../../../components/WorkButton";
import { deskApi, deskKeys, type LaterFiling, type MeetingProfile } from "../deskApi";
import { dateText, errorDetail } from "../votes";
import { billions, laterWhat, millions, pct, signedPct, years } from "./format";

// The figures of the filings as three plain lists: governance, pay and results, and the filings themselves. No boxes.

const NOT_FOUND = "Not found";

/** One line: the name, the value and a quiet note beside it. `warn` turns a value a person must look up amber. */
function Row({ label, value, note, warn }: { label: string; value: string | null; note?: string | null; warn?: boolean }) {
  return (
    <div className="fs-row">
      <dt>{label}</dt>
      <dd data-missing={value == null || undefined} data-warn={(warn && value == null) || undefined}>{value ?? NOT_FOUND}{value != null && note && <small>{note}</small>}</dd>
    </div>
  );
}

const orNull = (text: string) => (text === "–" ? null : text);

function List({ title, children }: { title: string; children: ReactNode }) {
  return <section aria-label={title}><h3>{title}</h3><dl>{children}</dl></section>;
}

export function FactSheet({ profile, meetingId, canWrite }: { profile: MeetingProfile; meetingId: string; canWrite: boolean }) {
  const k = profile.key_figures;
  const f = profile.figures;
  const auditor = k.auditor_tenure_years != null ? years(k.auditor_tenure_years) : null;
  return (
    <div className="fs">
      <List title="Governance">
        <Row label="Independent directors" value={orNull(pct(k.independence_pct))} warn />
        <Row label="Women on the board" value={orNull(pct(k.women_pct))} />
        <Row label="Chair and CEO" value={k.chair_ceo_combined == null ? null : k.chair_ceo_combined ? "Combined" : "Separate"} warn />
        <Row label="Say-on-pay support last year" value={orNull(pct(k.prior_say_on_pay_support_pct))} />
        <Row label={k.auditor ? `Auditor, ${k.auditor.replace(/ LLP$/, "")}` : "Auditor"} value={auditor} warn />
        <Row label="Other fees to audit fees" value={orNull(pct(k.non_audit_fee_pct))} />
      </List>
      <List title={`Pay and results${f?.fiscal_year ? ` ${f.fiscal_year}` : ""}`}>
        <Row label="CEO pay" value={orNull(millions(k.ceo_pay))} note={k.ceo_pay_change_pct != null ? signedPct(k.ceo_pay_change_pct) : null} warn />
        <Row label="CEO pay to median employee" value={k.ceo_pay_ratio != null ? `${k.ceo_pay_ratio}:1` : null} />
        {f && (
          <>
            <Row label="Shareholder return, 1 year" value={orNull(pct(f.tsr_pct))} note={f.peer_tsr_pct != null ? `peers ${pct(f.peer_tsr_pct)}` : null} />
            <Row label="Revenue" value={orNull(billions(f.revenue))} note={f.revenue_change_pct != null ? signedPct(f.revenue_change_pct) : null} />
            <Row label="Operating income" value={orNull(billions(f.operating_income))} />
            <Row label="Net income" value={orNull(billions(f.net_income))} />
          </>
        )}
      </List>
      <Filings profile={profile} meetingId={meetingId} canWrite={canWrite} />
    </div>
  );
}

export function Filings({ profile, meetingId, canWrite }: { profile: MeetingProfile; meetingId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const look = useMutation({ mutationFn: () => deskApi.laterFilings(meetingId), onSuccess: () => qc.invalidateQueries({ queryKey: deskKeys.profile(meetingId) }) });
  const quarter = profile.figures?.quarter;
  return (
    <section aria-label="Filings">
      <h3>Filings</h3>
      <ul>
        {profile.filings.map((f, i) => (
          <li key={`${f.form}-${i}`} className="fs-row">
            {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.form === "DEF 14A" ? "Proxy statement (DEF 14A)" : f.form}<Icon name="Open elsewhere" /></a> : <span>{f.form === "10-K" ? "Annual report (10-K)" : f.form === "10-Q" ? "Quarterly report (10-Q)" : f.form}</span>}
            <span>{f.filed_at ? dateText(f.filed_at) : f.form === "10-Q" && quarter ? quarter.label.replace(/^Quarter ended /, "to ") : (f.title ?? "").match(/\d{4}$/)?.[0] ?? ""}</span>
          </li>
        ))}
        {profile.later_filings.map((f) => <Later key={f.accession} filing={f} meetingId={meetingId} canWrite={canWrite} />)}
        {quarter && <li className="fs-row"><span>Revenue in the last quarter</span><span className="fs-value">{billions(quarter.revenue)}{quarter.revenue_change_pct != null && <small>{signedPct(quarter.revenue_change_pct)}</small>}</span></li>}
      </ul>
      {canWrite && (
        <p className="fs-look">
          <WorkButton className="link-button" onClick={async () => { await look.mutateAsync().catch(() => undefined); }}>Look for later filings</WorkButton>
          {look.isError && <span className="error-text" role="alert"> {errorDetail(look.error)}</span>}
        </p>
      )}
    </section>
  );
}

/** A filing made after the proxy statement: amber until a person has read it. */
function Later({ filing, meetingId, canWrite }: { filing: LaterFiling; meetingId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const check = useMutation({ mutationFn: () => deskApi.checkLater(meetingId, filing.accession, true), onSuccess: () => qc.invalidateQueries({ queryKey: deskKeys.profile(meetingId) }) });
  const what = `${laterWhat(filing.form, filing.items)} (${filing.form})`;
  return (
    <li className="fs-row fs-later" data-open={!filing.checked || undefined}>
      {filing.url ? <a href={filing.url} target="_blank" rel="noreferrer">{what}<Icon name="Open elsewhere" /></a> : <span>{what}</span>}
      <span>{filing.checked ? `Read by ${filing.checked_by}` : canWrite ? <button type="button" className="secondary" disabled={check.isPending} aria-busy={check.isPending} onClick={() => check.mutate()}>Mark as read</button> : dateText(filing.filed_at)}</span>
      {check.isError && <span className="error-text" role="alert">{errorDetail(check.error)}</span>}
    </li>
  );
}
