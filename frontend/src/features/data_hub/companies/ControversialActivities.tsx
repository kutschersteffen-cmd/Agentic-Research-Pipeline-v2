import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { dateText } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import { InvolvementRules } from "./InvolvementRules";
import type { IconName } from "../../../lib/icons";
import { plural } from "./company360";
import { BAR, segmentsOf, type Verdict } from "./involvementMap";
import { EvidenceMap } from "./EvidenceMap";
import { collect, exportInvolvement, hasEvidence, notInvolved, pct, useDocumentTitle, useInvolvementChange, useRules, VERDICTS, type ActivityVerdict, type Overview, type Rules } from "./involvement";
import "./company360.css";
import "./involvement.css";

type Props = { companyId: string; company: string; overview: Overview; open: string | null; onOpen: (activity: ActivityVerdict) => void };

const names = (list: { name: string }[]) => list.map((a) => a.name).join(", ");

/** What a person has to look at before the verdicts below can be trusted. */
function Notes({ overview: o }: { overview: Overview }) {
  const outdated = o.activities.filter((a) => a.evidence_outdated);
  const dropped = o.activities.filter((a) => o.dropped_corrections.some((d) => d.activity === a.activity));
  return (
    <>
      {o.collection === "failed" && <p className="error-text" role="alert">The evidence could not be collected: {o.collection_error || "the reason is not known"}</p>}
      {dropped.length > 0 && <p className="inv-note"><Icon name="Alert" />A corrected fit was dropped, because its text changed. Open to answer it again: {names(dropped)}.</p>}
      {outdated.length > 0 && <p className="inv-note"><Icon name="Outdated" />Evidence is outdated, because a definition or its search words changed. Collect again: {names(outdated)}.</p>}
      {hasEvidence(o) && o.newer_year_available && <p className="inv-note"><Icon name="Outdated" />Revenue of a newer year than {o.year} is there. Collect again to use it.</p>}
    </>
  );
}

/** How much of the list is ruled out, and why nothing can be when revenue is not explained. */
function Headline({ company, overview: o, rules }: { company: string; overview: Overview; rules: Rules | undefined }) {
  const ruledOut = notInvolved(o);
  const share = o.unexplained_pct;
  return (
    <div className="inv-headline">
      <h3>{ruledOut ? `${company} is not involved in ${ruledOut} of ${o.activities.length} activities` : `${company}: no activity can be ruled out yet`}</h3>
      {share === null && <p className="muted">The unexplained share of revenue is not known.</p>}
      {share !== null && rules && share > rules.max_unexplained_pct && <p className="muted">{pct(share)} of revenue is not explained. The rule allows {rules.max_unexplained_pct} %.</p>}
    </div>
  );
}

/** One part per verdict, as wide as its count; a click shows only its rows, a second click all. */
function VerdictBar({ activities, only, onOnly }: { activities: ActivityVerdict[]; only: Verdict | null; onOnly: (verdict: Verdict | null) => void }) {
  return (
    <div className="inv-bar" role="group" aria-label="Show only one verdict">
      {BAR.map(([verdict, word]) => {
        const count = activities.filter((a) => a.verdict === verdict).length;
        return count > 0 && <button key={verdict} type="button" data-verdict={verdict} title={VERDICTS[verdict]} style={{ flexGrow: count }} aria-pressed={only === verdict} onClick={() => onOnly(only === verdict ? null : verdict)}>{count} {word}</button>;
      })}
    </div>
  );
}

function WhereFrom({ companyId, company, overview: o }: { companyId: string; company: string; overview: Overview }) {
  const titleOf = useDocumentTitle(companyId);
  const segments = segmentsOf(o);
  const titles = [...new Set(segments.map((s) => titleOf(s.source)).filter(Boolean))].join(", ");
  const steps: { icon: IconName; by: string; title: string; text: string }[] = [
    { icon: "Report", by: `Published by ${company}`, title: titles || "Source not stored", text: `${plural(Math.max(0, ...o.activities.map((a) => a.search?.documents ?? 0)), "document")} searched.` },
    { icon: "Source", by: "Taken from the reports", title: "Revenue, descriptions, passages", text: `Revenue and text of ${plural(segments.filter((s) => s.text).length, "segment")}, and the passages with a search word.` },
    { icon: "Research", by: "Read by an AI model", title: "What does each text say?", text: "The model sorts each text and must quote it. A quote that is not in the report word for word does not count." },
    { icon: "Rule", by: "Decided by fixed rules", title: "Proposed verdict", text: `Rules version ${o.rules_version}. The model never decides. A person confirms or changes it.` },
  ];
  return (
    <section>
      <h3>Where this comes from</h3>
      <ol className="inv-from">{steps.map((s) => <li key={s.by}><p className="inv-by"><Icon name={s.icon} />{s.by}</p><b>{s.title}</b><p className="muted">{s.text}</p></li>)}</ol>
    </section>
  );
}

/** The block "Controversial activities" of the ledger (spec involvement-evidence-map): what the company does not do, where that comes from, and which segment could contain it. */
export function ControversialActivities({ companyId, company, overview: o, open, onOpen }: Props) {
  const me = useMe();
  const mayAct = !!me && me.role !== "viewer";
  const rules = useRules().data;
  const [picked, setPicked] = useState<Verdict | null>(null);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [exportError, setExportError] = useState("");
  const start = useInvolvementChange(companyId, () => collect(companyId));
  const running = o.collection === "running";
  const evidence = hasEvidence(o);

  const button = mayAct && (
    <WorkButton className={evidence ? "secondary" : "co-primary"} disabled={running || (!evidence && !o.newer_year_available)} onClick={() => start.mutateAsync(undefined).catch(() => undefined)}>
      <Icon name={evidence ? "Refresh" : "Start"} />{evidence ? "Collect again" : "Collect evidence"}
    </WorkButton>
  );
  const tools = (
    <div className="inv-tools">
      <span className="muted">{running ? "Collecting again…" : o.collected_at && `Collected ${dateText(o.collected_at)}`}</span>
      <button type="button" className="secondary" onClick={() => setRulesOpen(true)}><Icon name="Rule" />Rules</button>
      {evidence && <WorkButton className="secondary" onClick={() => exportInvolvement(companyId, o.year).then(() => setExportError(""), (e) => setExportError(apiMessage(e)))}><Icon name="Download" />Export</WorkButton>}
      {evidence && button}
    </div>
  );
  const only = o.activities.some((a) => a.verdict === picked) ? picked : null; // a verdict that no activity has any more hides nothing
  const rows = BAR.flatMap(([verdict]) => (only && only !== verdict ? [] : o.activities.filter((a) => a.verdict === verdict)));
  const { shown, search } = useListSearch(rows, (a) => `${a.name} ${VERDICTS[a.verdict]}`, "Search activities", true, "Nothing matches.", tools);

  return (
    <div className="inv">
      <Notes overview={o} />
      {start.isError && <p className="error-text" role="alert">{apiMessage(start.error)}</p>}
      {exportError && <p className="error-text" role="alert">{exportError}</p>}
      {evidence ? (
        <>
          <Headline company={company} overview={o} rules={rules} />
          <VerdictBar activities={o.activities} only={only} onOnly={setPicked} />
          <WhereFrom companyId={companyId} company={company} overview={o} />
          <section>
            <h3>Evidence map</h3>
            <p className="muted">Can the activity sit in one of the businesses? The columns are the segments with their share of revenue.</p>
            {search}
            <EvidenceMap overview={o} rules={rules} rows={shown} open={open} onOpen={onOpen} />
            <p className="muted">A verdict is a proposal until a person confirms it.</p>
          </section>
        </>
      ) : (
        <div className="inv-empty">
          {running ? <p className="loading" role="status">Collecting evidence for {o.activities.length} activities…</p> : <p>No evidence collected yet.</p>}
          {!running && !o.newer_year_available && <p className="muted">Extract revenue by segment first.</p>}
          <div className="inv-tools">{button}<button type="button" className="secondary" onClick={() => setRulesOpen(true)}><Icon name="Rule" />Rules</button></div>
        </div>
      )}
      {rulesOpen && <InvolvementRules mayEdit={mayAct} onClose={() => setRulesOpen(false)} />}
    </div>
  );
}
