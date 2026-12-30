import { useContext, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import { LoadError } from "../../../../components/LoadError";
import { Modal } from "../../../../components/ui/Modal";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../../../lib/contextPanel";
import { useMe } from "../../../../lib/reviewer";
import { Analysis } from "../Analysis";
import { deskApi, deskKeys } from "../deskApi";
import { GapSearch } from "../GapSearch";
import { policyKeys } from "../policies";
import { factName, itemFacts, missingFacts, readBlind, reviewKeys, reviewsApi, writeBlind, type RatingIn } from "../reviews";
import { SourceDocument } from "../SourceDocument";
import { errorDetail, voteKeys, votesApi, type MeetingDetail, type MeetingFact, type MeetingItem, type TraceEntry } from "../votes";
import { BallotItems, EarlierVersion, Unevaluated, type Judgement } from "./BallotItems";
import { isAgainst } from "./format";
import { Committees } from "./Committees";
import { FactTable, Sources } from "./Facts";
import { CorrectionForm, DIFFERS, newDraft, ratingOf, sentence, subjects, type Draft } from "./Rating";
import "../../../../styles/ballot.css";
import { BallotTable } from "./BallotTable";
import { FactCharts } from "./FactCharts";
import { FactSheet } from "./FactSheet";
import { CompanyLine, Findings, KeyFigures, Memo, Summary } from "./ResearchTop";
import { useViewed, useViewedJudgements } from "./viewed";

const NEXT = (window as unknown as { __next?: boolean }).__next === true; // prototype switch: today or without boxes
const CHARTS = (window as unknown as { __charts?: boolean }).__charts === true; // the figures as charts instead of lists

/** `#/proxybeacon/research?meeting=<id>`: one meeting with the research of the filings and the ballot items with the engine's trace.
 * Without a meeting, the newest researched one opens. */
export function Research({ meetingId, itemId }: { meetingId: string | null; itemId: string | null }) {
  if (!meetingId) return <Newest />;
  return <Meeting key={meetingId} meetingId={meetingId} itemId={itemId} />;
}

/** The pressed button (Confirm, Undo) goes away with its press: keyboard focus stays in the same item, on its first button. */
export const keepFocus = (itemId: string, tries = 60): number => requestAnimationFrame(() => {
  const item = `[data-item="${CSS.escape(itemId)}"]`;
  if (document.activeElement === document.body) document.querySelector<HTMLElement>(`${item} .dk-do button`)?.focus();
  else if (tries > 0 && document.activeElement?.closest(item)) keepFocus(itemId, tries - 1); // the pressed button is not gone yet
});

function Newest() {
  const list = useQuery({ queryKey: reviewKeys.meetings, queryFn: reviewsApi.meetings });
  if (list.isPending) return <p className="pd-state loading">Loading meetings…</p>;
  if (list.isError) return <LoadError what="The meetings" error={list.error} />;
  const newest = [...list.data.meetings].sort((a, b) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? ""))[0];
  if (!newest) {
    return (
      <>
        <p className="pd-say">No finished research yet.</p>
        <p className="pd-lead">Load the filings of a company on the Overview, or let Argus finish the proxy research for a meeting.</p>
        <p><a className="button-link secondary" href="#/proxybeacon">Open the Overview</a></p>
      </>
    );
  }
  return <Navigate replace to={`/proxybeacon/research?meeting=${encodeURIComponent(newest.meeting_id)}`} />;
}

type Panel = { kind: "item"; itemId: string; opensOn?: string } | { kind: "committees" } | null;
type Deciding = { item: MeetingItem; draft: Draft };

function Meeting({ meetingId, itemId }: { meetingId: string; itemId: string | null }) {
  const qc = useQueryClient();
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  const meeting = useQuery({ queryKey: voteKeys.meeting(meetingId), queryFn: () => votesApi.meeting(meetingId) });
  const reviews = useQuery({ queryKey: reviewKeys.reviews(meetingId), queryFn: () => reviewsApi.reviews(meetingId) });
  const profile = useQuery({ queryKey: deskKeys.profile(meetingId), queryFn: () => deskApi.profile(meetingId) });
  const viewed = useViewed();
  const { judged, pending } = useViewedJudgements(viewed, [meetingId]);
  const [blind, setBlind] = useState(readBlind);
  const [memo, setMemo] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [factId, setFactId] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<Deciding | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const showPanel = useContext(PanelShowContext);

  const data = meeting.data;
  const ratings = reviews.data?.ratings ?? {};
  const firstRec = data?.items.find((i) => i.recommendation)?.recommendation;
  const version = viewed.isHouse ? firstRec?.policy_version : viewed.policy?.version;
  const content = useQuery({ queryKey: policyKeys.content(version ?? 0), queryFn: () => votesApi.version(version ?? 0), enabled: version != null });
  const names = useMemo(() => new Map((content.data?.rules ?? []).flatMap((r) => (r.name ? [[r.rule_id, r.name] as const] : []))), [content.data]);

  const judgement = (item: MeetingItem): Judgement | null => {
    if (viewed.isHouse) return item.recommendation ? { direction: item.recommendation.policy_direction, trace: item.recommendation.trace } : null;
    const j = judged?.get(item.item_id);
    return j ? { direction: j.direction, trace: j.trace as unknown as TraceEntry[] } : pending ? { direction: null, trace: [] } : null;
  };

  useEffect(() => {
    if (itemId && data) document.querySelector(`[data-item="${CSS.escape(itemId)}"]`)?.scrollIntoView?.({ block: "center" });
  }, [itemId, data]);

  const done = async () => {
    await qc.invalidateQueries({ queryKey: reviewKeys.reviews(meetingId) });
    void qc.invalidateQueries({ queryKey: reviewKeys.all });
    void qc.invalidateQueries({ queryKey: ["stewardiq", "vote", "log"] });
  };
  const rate = useMutation({ mutationFn: ({ item, body }: { item: string; body: RatingIn }) => reviewsApi.rate(item, body) });
  const withdraw = useMutation({ mutationFn: (item: string) => reviewsApi.withdraw(item) });
  const run = async (item: MeetingItem, call: () => Promise<unknown>) => {
    setBusy(item.item_id);
    setFailed(null);
    try { await call(); await done(); } catch (e) { setFailed(errorDetail(e)); } finally { setBusy(null); keepFocus(item.item_id); }
  };

  const decide = (item: MeetingItem, j: Judgement, hidden: boolean) => {
    const was = ratings[item.item_id]?.direction ?? j.direction;
    const other = was === "against" ? "for" : was === "for" ? "against" : ""; // an open item starts without a proposal
    setDeciding({ item, draft: { ...newDraft(hidden), ...(hidden ? {} : { direction: other }) } });
  };
  const correct = (item: MeetingItem, from: Partial<Draft>) => {
    if (ratings[item.item_id] || !viewed.isHouse) return;
    const rec = item.recommendation;
    setDeciding({ item, draft: { ...newDraft(blind && !ratings[item.item_id]), ...(rec && !blind ? { direction: rec.policy_direction as Draft["direction"] } : {}), ...from } });
  };

  const item = panel?.kind === "item" ? data?.items.find((i) => i.item_id === panel.itemId) ?? null : null;
  const documentId = profile.data?.filings.find((f) => f.form === "DEF 14A")?.document_id ?? profile.data?.filings.find((f) => f.document_id)?.document_id ?? null;
  const people = useMemo(() => [...new Set((data?.items ?? []).flatMap((i) => (i.director_name ? [i.director_name] : [])))], [data]);

  const selection = useMemo<PanelSelection | null>(() => {
    if (!data || !reviews.data) return null;
    if (panel?.kind === "committees") {
      return { title: "Committees", detail: data.company_name ?? undefined, tabs: {}, panes: [{ id: "committees", label: "Committees", content: <Committees meetingId={meetingId} documentId={documentId} people={people} canWrite={canWrite} /> }] };
    }
    if (!item) return null;
    const rated = ratings[item.item_id];
    const facts = itemFacts(data, item);
    const missing = missingFacts(item.recommendation);
    const fact = facts.find((f) => f.fact_id === factId) ?? facts.find((f) => f.document_id) ?? null;
    return {
      title: `Item ${item.item_number}`, detail: item.description ?? undefined, tabs: {}, opensOn: panel?.kind === "item" ? panel.opensOn : undefined,
      panes: [
        {
          id: "facts", label: "Facts",
          content: (
            <div className="pd-detail dk-facts">
              <p className="pd-note">Facts from Argus. Pick one to read its source, then confirm it or mark it as wrong.</p>
              <FactTable
                meetingId={meetingId} facts={facts} missing={missing} checked={reviews.data.fact_checks} picked={fact?.fact_id ?? null} canWrite={canWrite}
                onPick={(id) => { setFactId(id); }}
                onWrong={(f: MeetingFact) => correct(item, { cause: "fact_wrong", subject: f.fact_id })}
                onReport={rated ? null : (key) => correct(item, { cause: "fact_missing", subject: key })}
              />
              <GapSearch meeting={data} canWrite={canWrite} label={factName} unread="Check by hand" />
            </div>
          ),
        },
        { id: "sources", label: "Sources", content: <div className="pd-detail"><Sources meeting={data} item={item} others={reviews.data.others[item.item_id]} hidden={blind && !rated} canWrite={canWrite} /></div> },
        ...(blind && !rated ? [] : [{ id: "analysis", label: "Analysis", content: <div className="pd-detail"><Analysis itemId={item.item_id} canWrite={canWrite} /></div> }]),
        { id: "document", label: "Document", content: <SourceDocument fact={fact} /> },
      ],
    };
    // `correct` only reads state through its arguments' closure at call time; the panel is rebuilt when the data it shows changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, reviews.data, panel, item, factId, blind, canWrite, meetingId, documentId, people, viewed.isHouse]);
  useContextSelection(selection);

  if (meeting.error || reviews.error || profile.error) return <LoadError what="The meeting" error={meeting.error ?? reviews.error ?? profile.error} />;
  if (!data || !reviews.data || !profile.data) return <p className="pd-state loading">Loading the meeting…</p>;
  const p = profile.data;
  const rated = data.items.filter((i) => ratings[i.item_id]).length;
  const allVisible = !blind || rated === data.items.length;
  const counts = data.items.map((i) => ({ i, final: ratings[i.item_id]?.direction ?? judgement(i)?.direction ?? null }));
  const against = counts.filter((c) => isAgainst(c.final)).length;
  const open = counts.filter((c) => c.final === "refer" || c.final === null).length;
  const openItem = (i: MeetingItem) => { setPanel({ kind: "item", itemId: i.item_id }); setFactId(null); showPanel("facts"); };

  return (
    <div className="dk-page dk-research">
      <CompanyLine
        profile={p} meetingId={meetingId} canWrite={canWrite} memoAllowed={allVisible} memoOpen={memo}
        onMemo={() => setMemo(!memo)} onCommittees={() => { setPanel({ kind: "committees" }); showPanel("committees"); }}
      />
      {CHARTS ? <FactCharts key={p.company} profile={p} meetingId={meetingId} canWrite={canWrite} traces={allVisible ? data.items.flatMap((i) => judgement(i)?.trace ?? []) : []} />
        : NEXT ? <FactSheet profile={p} meetingId={meetingId} canWrite={canWrite} /> : <><KeyFigures profile={p} /><Summary profile={p} meetingId={meetingId} canWrite={canWrite} /></>}
      {memo && allVisible && <Memo meetingId={meetingId} version={viewed.isHouse ? null : viewed.policy?.version ?? null} onClose={() => setMemo(false)} />}
      <Findings profile={p} names={names} />
      <section className="dk-ballot" aria-label="Ballot items and rules engine trace">
        <div className={NEXT ? "dk-head bt-head" : "dk-head"}>
          <h2>{!NEXT && <Icon name="Rule" />}{NEXT ? "Ballot" : "Ballot items and rules engine trace"} <span className="dk-count">{data.items.length}</span></h2>
          <span className="dk-policy-line">
            <label className="pd-blind"><input type="checkbox" checked={blind} onChange={(e) => { setBlind(e.target.checked); writeBlind(e.target.checked); }} /> Hide the recommendation until I have rated</label>
            <span className="pd-quiet">Policy: <b>{viewed.name}</b></span>
          </span>
        </div>
        {(!NEXT || !viewed.isHouse) && <p className="pd-quiet dk-counts">
          {rated} of {data.items.length} rated{!NEXT && allVisible && <>, {against} against, {open} open</>}.
          {!viewed.isHouse && <> Switch to the house policy to decide.</>} ARP sends no votes; a rating only improves the research and the policy.
        </p>}
        {failed && <p className="error-text" role="alert">{sentence(failed)}</p>}
        {viewed.isHouse && viewed.policy && !data.frozen_at && <EarlierVersion items={data.items} version={viewed.policy.version} meetingId={meetingId} canWrite={canWrite} />}
        <Unevaluated open={data.items.filter((i) => !judgement(i)).length} all={data.items.length} meetingId={meetingId} canWrite={canWrite} />
        {NEXT ? (
        <BallotTable
          rated={`${rated} of ${data.items.length} rated. ARP sends no votes.`}
          items={data.items} judged={judgement} ratings={ratings} facts={data.facts} names={names} blind={blind}
          canWrite={canWrite} decidable={viewed.isHouse} busy={busy}
          onDecide={decide}
          onConfirm={(i, direction) => void run(i, () => rate.mutateAsync({ item: i.item_id, body: { direction: direction as RatingIn["direction"] } }))}
          onUndo={(i) => void run(i, () => withdraw.mutateAsync(i.item_id))}
          onDetails={openItem}
          onOpenInFiling={(f) => { setFactId(f.fact_id); const it = data.items.find((x) => x.recommendation?.trace.some((t) => t.fact_ids.includes(f.fact_id))); if (it) setPanel({ kind: "item", itemId: it.item_id, opensOn: "document" }); showPanel("document"); }}
        />
        ) : (
        <BallotItems
          ticker={p.ticker ?? ""} items={data.items} judged={judgement} ratings={ratings} facts={data.facts} names={names} blind={blind}
          canWrite={canWrite} decidable={viewed.isHouse} busy={busy}
          onDecide={decide}
          onConfirm={(i, direction) => void run(i, () => rate.mutateAsync({ item: i.item_id, body: { direction: direction as RatingIn["direction"] } }))}
          onUndo={(i) => void run(i, () => withdraw.mutateAsync(i.item_id))}
          onDetails={openItem}
          onOpenInFiling={(f) => { setFactId(f.fact_id); const it = data.items.find((x) => x.recommendation?.trace.some((t) => t.fact_ids.includes(f.fact_id))); if (it) setPanel({ kind: "item", itemId: it.item_id, opensOn: "document" }); showPanel("document"); }}
        />
        )}
      </section>
      {deciding && (
        <Decide
          meeting={data} deciding={deciding} blind={blind} onClose={() => setDeciding(null)}
          onSave={async (body) => { await rate.mutateAsync({ item: deciding.item.item_id, body }); await done(); setDeciding(null); }}
          setDraft={(draft) => setDeciding({ item: deciding.item, draft })}
        />
      )}
    </div>
  );
}

/** `Decide` and `Override`: direction, what was wrong and the reason; the stored recommendation never changes. */
function Decide({ meeting, deciding, blind, onClose, onSave, setDraft }: {
  meeting: MeetingDetail; deciding: Deciding; blind: boolean; onClose: () => void; onSave: (body: RatingIn) => Promise<void>; setDraft: (d: Draft) => void;
}) {
  const { item, draft } = deciding;
  const facts = itemFacts(meeting, item);
  const missing = missingFacts(item.recommendation);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (d: Draft) => {
    setBusy(true);
    setError(null);
    try { await onSave(ratingOf(d, item, facts)); } catch (e) {
      if (errorDetail(e) === DIFFERS) setDraft({ ...d, cause: "judgement" });
      setError(errorDetail(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={`${item.item_number ? `Item ${item.item_number}: ` : ""}${blind && draft.cause === null ? "Your rating" : "Decide or override"}`} onClose={onClose} compact>
      <div className="dk-decide"><CorrectionForm draft={draft} options={subjects(draft.cause, item, facts, missing)} busy={busy} onDraft={(d) => (d ? setDraft(d) : onClose())} onSave={(d) => void save(d)} /></div>
      {error && <p className="error-text" role="alert">{sentence(error)}</p>}
    </Modal>
  );
}
