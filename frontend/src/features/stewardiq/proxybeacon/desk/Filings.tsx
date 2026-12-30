import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { WorkButton } from "../../../../components/WorkButton";
import { deskApi, deskKeys, type LaterFiling, type MeetingProfile } from "../deskApi";
import { dateText, errorDetail } from "../votes";
import { billions, laterWhat, signedPct } from "./format";

const FORM: Record<string, string> = { "DEF 14A": "Proxy statement", "10-K": "Annual report", "10-Q": "Quarterly report" };
const named = (form: string) => (FORM[form] ? `${FORM[form]} (${form})` : form);

/** The filings behind the figures, in one line. */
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
            {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{named(f.form)}<Icon name="Open elsewhere" /></a> : <span>{named(f.form)}</span>}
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
      <span>
        {dateText(filing.filed_at)}{filing.checked ? `. Checked by ${filing.checked_by}${filing.checked_at ? `, ${dateText(filing.checked_at)}` : ""}` : ". Read it before you recommend."}
        {!filing.checked && canWrite && <button type="button" className="secondary" disabled={check.isPending} aria-busy={check.isPending} onClick={() => check.mutate()}>Mark as checked</button>}
      </span>
      {check.isError && <span className="error-text" role="alert">{errorDetail(check.error)}</span>}
    </li>
  );
}
