import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { CompanyLogo } from "../../../../components/ui/CompanyLogo";
import { Menu, MenuItem } from "../../../../components/ui/Menu";
import { Modal } from "../../../../components/ui/Modal";
import { deskApi, deskKeys, type MeetingProfile } from "../deskApi";
import { ruleName } from "../reviews";
import { dateText, errorDetail } from "../votes";
import { CsvButtons } from "./CsvButtons";

// The top of Research & Ballot: the company line, the memo and the findings that stand on no item.

export function CompanyLine({ profile, company, meetingId, canWrite, onCommittees, onMemo, memoAllowed }: {
  profile: MeetingProfile; company: string | null; meetingId: string; canWrite: boolean; onCommittees: () => void; onMemo: () => Promise<void>; memoAllowed: boolean;
}) {
  const [writing, setWriting] = useState(false);
  const sec = profile.cik ? `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${encodeURIComponent(profile.cik)}&type=DEF+14A` : null;
  return (
    <div className="dk-company-line" data-meeting={meetingId}>
      <div>
        <div className="dk-company">
          {profile.ticker && <span className="dk-ticker">{profile.ticker}</span>}
          <h2 className="ui-company"><CompanyLogo company={company} name={profile.company} size="page" /><span>{profile.company}</span></h2>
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
        {memoAllowed && <button type="button" aria-busy={writing} onClick={() => { if (writing) return; setWriting(true); void onMemo().finally(() => setWriting(false)); }}><Icon name="Report" />Generate research memo</button>}
        {!canWrite && <span className="pd-quiet">You can read this research. Rating it needs the analyst role.</span>}
      </div>
    </div>
  );
}

export const memoQuery = (meetingId: string, version: number | null) => ({ queryKey: deskKeys.memo(meetingId, version), queryFn: () => deskApi.memo(meetingId, version) });

/** The memo in a small window over the page, with its export. */
export function Memo({ meetingId, version, company, onClose }: { meetingId: string; version: number | null; company: string; onClose: () => void }) {
  const memo = useQuery(memoQuery(meetingId, version));
  const file = useMutation({ mutationFn: (format: "docx" | "pdf") => deskApi.memoFile(meetingId, version, format) });
  const copy = useMutation({ mutationFn: async (text: string) => navigator.clipboard.writeText(text) }); // no clipboard without https
  const foot = memo.data && (
    <Menu className="dk-memo-export" label={<><Icon name="Download" />Export</>} align="right" busy={file.isPending}>
      <MenuItem onClick={() => file.mutate("docx")}>Word</MenuItem>
      <MenuItem onClick={() => file.mutate("pdf")}>PDF</MenuItem>
      <MenuItem onClick={() => copy.mutate(memo.data)}><Icon name="Copy" />Copy the text</MenuItem>
    </Menu>
  );
  return (
    <Modal title={`Research memo: ${company}`} onClose={onClose} compact soft foot={foot}>
      {memo.isPending && <p className="pd-quiet loading">Writing the memo…</p>}
      {memo.isError && <p className="error-text" role="alert">The memo could not be written: {errorDetail(memo.error)}</p>}
      {memo.data && <MemoText text={memo.data} />}
      {file.isError && <p className="error-text" role="alert">The file could not be made: {errorDetail(file.error)}</p>}
      <p className="pd-quiet" role="status">{copy.isSuccess && "Copied."}</p>
      {copy.isError && <p className="error-text" role="alert">The browser did not allow the copy. Export the memo as Word or PDF instead.</p>}
    </Modal>
  );
}

/** The lines of the memo: its first one is the title of the window, `1. …` a heading and `• …` a point. */
function MemoText({ text }: { text: string }) {
  const [, policy, ...lines] = text.split("\n");
  return (
    <div className="dk-memo">
      <p className="pd-quiet">{policy}</p>
      {lines.filter(Boolean).map((line, i) => (/^\d+\. /.test(line) ? <h4 key={i}>{line.charAt(3)}{line.slice(4).toLowerCase()}</h4> : <p key={i} data-point>{line.replace(/^• /, "")}</p>))}
    </div>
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
