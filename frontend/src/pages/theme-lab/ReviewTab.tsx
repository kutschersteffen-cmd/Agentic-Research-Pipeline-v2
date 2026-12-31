import { useEffect, useState } from "react";
import { ConfidenceBadge } from "../../components/ConfidenceBadge";
import { Icon } from "../../components/Icon";
import { Toast, type Said } from "../../components/ui/Toast";
import { EXPOSURE } from "../theme-builder/RatingCells";
import { HowLinked, RatingEvidence } from "../theme-builder/RatingEvidence";
import { Way } from "../theme-builder/StageLists";
import { PAGES, searchHref } from "../theme-builder/address";
import { Failure, Field, ListWindow, Loading, Note, Section, SidePanel, StepPage, count, isLong, usePick, useRights } from "../theme-builder/parts";
import { refOf, useRatings, useRunView, useStages, useThemeAction, type CompanyRating, type ThemeState } from "../theme-builder/themeApi";
import { GROUP_NAMES, GROUP_TEXTS, NO_LEVEL, SHOWS, canApprove, decisionWord, hasConfidence, hasLevel, levelOf, needsYou, neighbour, nextOpen, proposal, tally, type Show } from "./reviewLogic";
import { decide, setClear, useClear, type ClearGroup, type Verdict } from "./reviewApi";
import { ValuePanel, ValueTable, ValuesGroup } from "./values/ReviewValues";
import { decideValue, setClearValues, startValues, useValues, type ValueRow, type ValueVerdict } from "./values/valuesApi";
import { canDecideValue, fieldOf, missingText, needsValue, nextValue, touchedValue, valueKey, valueOfKey } from "./values/valuesLogic";

const TITLE = PAGES[2][1];
const QUESTION = "What does a person decide?";
const LEVELS = ["High", "Medium", "Low"] as const;
type Level = (typeof LEVELS)[number];
const resultHref = (t: ThemeState) => searchHref(refOf(t), "result");

/** Single letters work while nobody types: A, E and R answer the picked company, the arrows move through the list. */
function useKeys(keys: Record<string, () => void>) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement | null)?.closest?.("input, textarea, select, [contenteditable]");
      const act = e.repeat || e.metaKey || e.ctrlKey || e.altKey || typing ? undefined : keys[e.key.length === 1 ? e.key.toLowerCase() : e.key];
      if (!act) return;
      e.preventDefault();
      act();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });
}

/** Search & Results, tab Review: one list for everything a person has to decide, and below it the clear results, approved a group at a time. */
export function ReviewTab({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const ratings = useRatings(ref, theme.ratings.submission);
  const clear = useClear(ref);
  const run = useRunView(ref);
  const stages = useStages(ref);
  const { canEdit } = useRights();
  const { picked, pick, close } = usePick<string>();
  const [show, setShow] = useState<Show>("needs");
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [said, setSaid] = useState<Said | null>(null);
  const [overriding, setOverriding] = useState(false);
  const [note, setNote] = useState("");
  const [seeing, setSeeing] = useState<string | null>(null);
  const rows = ratings.data ?? [];
  const editable = canEdit && (theme.ratings.state === "draft" || theme.ratings.state === "sent_back");
  const { clear_open: clearOpen, points_open: pointsOpen } = theme.ratings;
  const values = useValues(ref);
  const view = values.data && values.data.state !== "off" ? values.data : undefined;
  const valueRows = view?.rows ?? [];
  const needValues = valueRows.filter(needsValue);
  const valuesOpen = view ? needValues.length : theme.ratings.values_open ?? 0; // the rows: they are read again while the values are read, the theme is not
  const touched = valueRows.filter(touchedValue);
  const valueRow = valueOfKey(view, picked);
  const readingValues = view?.state === "running" || view?.state === "stopping";

  /** Another company is picked: what was typed for the one before belongs to it, so it goes. */
  const go = (id: string) => { setOverriding(false); setNote(""); recordValue.reset(); pick(id); };
  /** After a decision: the next open row, else nothing is picked. */
  const goOn = (id: string | undefined) => { if (id) go(id); else { setOverriding(false); setNote(""); close(); } };

  const undo = useThemeAction((back: () => Promise<unknown>) => back());
  const record = useThemeAction(async ({ row, verdict }: { row: CompanyRating; verdict: Verdict }) => ({ row, verdict, back: await decide(ref, row, verdict) }), ({ row, verdict, back }) => {
    setSaid({ text: `${VERB[verdict.kind]} ${row.name}.`, undo: () => undo.mutate(back) });
    goOn(nextOpen(rows, row.company_id) ?? needValues.map(valueKey)[0]);
  });
  const bulk = useThemeAction(async ({ chosen, values, kind }: { chosen: CompanyRating[]; values: ValueRow[]; kind: "approve" | "reject" }) => {
    const doable = chosen.filter((r) => kind === "reject" || canApprove(r));
    const uncorrected = values.filter((r) => kind === "reject" || r.decision?.state !== "corrected"); // approving would put the value of ARP back in place of the person's
    for (const row of doable) await decide(ref, row, { kind, note: "" });
    for (const row of uncorrected) await decideValue(ref, row, { kind, note: "" });
    return { skipped: chosen.length - doable.length, corrected: values.length - uncorrected.length };
  }, ({ skipped, corrected }) => {
    setChecked(new Set());
    const text = [
      skipped ? `${skipped} ${skipped === 1 ? "has" : "have"} no level and stay${skipped === 1 ? "s" : ""} open.` : "",
      corrected ? `${corrected} ${corrected === 1 ? "value was" : "values were"} overridden and stay${corrected === 1 ? "s" : ""} so.` : "",
    ].filter(Boolean).join(" ");
    setSaid(text ? { text, lasting: true } : null);
  });
  const approveGroup = useThemeAction(({ ids, approved }: { ids: string[]; approved: boolean }) => setClear(ref, ids, approved));
  const approveValues = useThemeAction(({ pairs, approved }: { pairs: [string, string][]; approved: boolean }) => setClearValues(ref, pairs, approved));
  const readValues = useThemeAction(() => startValues(ref, null));
  const recordValue = useThemeAction(async ({ row, verdict }: { row: ValueRow; verdict: Exclude<ValueVerdict, { kind: "undo" }> }) => {
    await decideValue(ref, row, verdict);
    return { row, verdict };
  }, ({ row, verdict }) => {
    const name = fieldOf(view, row)?.name ?? row.field_id;
    setSaid({ text: `${VALUE_VERB[verdict.kind]} ${row.name}: ${name}.`, undo: () => undo.mutate(() => decideValue(ref, row, { kind: "undo" })) });
    goOn(nextValue(valueRows, valueKey(row)) ?? open[0]?.company_id);
  });

  const open = rows.filter(needsYou);
  const shown = rows.filter(SHOWS.find(([id]) => id === show)![2]);
  const shownValues = show === "needs" ? needValues : show === "values" || show === "all" ? touched : [];
  const listed = [...shown, ...shownValues.map((r) => ({ company_id: valueKey(r) }))]; // companies, then values, as they stand on the page
  const row = rows.find((r) => r.company_id === picked);
  const done = tally(rows);
  const entries = stages.data?.companies ?? [];
  const way = row ? entries.find((c) => c.company_id === row.company_id) : undefined;
  const without = run.data?.rows.filter((r) => r.status === "no_report").length ?? 0;
  const busy = record.isPending || bulk.isPending || recordValue.isPending;
  const check = (id: string, on: boolean) => setChecked((now) => { const next = new Set(now); if (on) next.add(id); else next.delete(id); return next; });
  const decideChecked = (kind: "approve" | "reject") => bulk.mutate({ chosen: rows.filter((r) => checked.has(r.company_id)), values: valueRows.filter((r) => checked.has(valueKey(r))), kind });
  const verdict = (kind: "approve" | "reject") => {
    if (valueRow) return editable && !busy && canDecideValue(valueRow) && recordValue.mutate({ row: valueRow, verdict: { kind, note: note.trim() } });
    return row && editable && !busy && (kind === "reject" || canApprove(row)) && record.mutate({ row, verdict: { kind, note: note.trim() } });
  };
  useKeys({
    a: () => verdict("approve"), r: () => verdict("reject"), e: () => { if ((row || valueRow) && editable) setOverriding(true); },
    ArrowDown: () => { const next = neighbour(listed, picked ?? undefined, 1); if (next) go(next); },
    ArrowUp: () => { const next = neighbour(listed, picked ?? undefined, -1); if (next) go(next); },
  });

  if (!ratings.data) return <StepPage title={TITLE} theme={theme} question={QUESTION}>{ratings.error ? <Failure of={ratings.error} /> : <Loading />}</StepPage>;
  const decisions = pointsOpen + valuesOpen;
  const heading = decisions === 0 ? "Nothing left to review" : `${decisions} ${decisions === 1 ? "needs" : "need"} your decision`;
  const next = decisions === 0 && clearOpen === 0 ? <a className="button-link" href={resultHref(theme)}>Next: Result</a> : <button type="button" disabled title={`${count(decisions, "point", "points")} and ${count(clearOpen, "clear result", "clear results")} are open`}>Next: Result</button>;
  return (
    <StepPage title={TITLE} theme={theme} question={QUESTION} actions={next}>
    <div className="tl-review">
      <h2>{heading}</h2>
      <Failure of={record.error ?? bulk.error ?? approveGroup.error ?? undo.error ?? (valueRow ? null : recordValue.error) ?? approveValues.error ?? readValues.error ?? values.error} />
      {view && view.missing > 0 && !readingValues && (
        <Note action={editable && <button type="button" disabled={readValues.isPending} aria-busy={readValues.isPending} onClick={() => readValues.mutate()}>Read the values</button>}>{missingText(view.missing)}</Note>
      )}
      {!editable && canEdit && <Note>{theme.ratings.state === "in_review" ? "The list waits for approval. Take it back to change a decision." : "The list is approved."}</Note>}
      <ListWindow rows={shown} of={show === "values" ? 0 : rows.length} name={(r) => r.name} find="Find a company" empty={show !== "needs" ? undefined : needValues.length > 0 ? "No company needs a decision." : "Nothing needs a decision."} head={<>
        <div className="seg" role="group" aria-label="Which companies">
          {SHOWS.filter(([id]) => id !== "values" || view).map(([id, label, fits]) => <button key={id} type="button" aria-pressed={show === id} onClick={() => setShow(id)}>{label} {id === "needs" ? open.length + needValues.length : id === "values" ? touched.length : id === "all" ? rows.length + touched.length : rows.filter(fits).length}</button>)}
        </div>
        {editable && checked.size > 0 && (
          <div className="tb-actions">
            <button type="button" disabled={busy} aria-busy={bulk.isPending} onClick={() => decideChecked("approve")}>Approve {checked.size}</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => decideChecked("reject")}>Reject {checked.size}</button>
          </div>
        )}
      </>}>{(found) => found.length === 0 ? null : (
        <>
        {view && shownValues.length > 0 && <h3>Does the company belong to the theme?</h3>}
        <table className="tb-table phone-rows" aria-label="Companies to review">
          <thead><tr>
            {editable && <th className="tb-w-check"><span className="visually-hidden">Select</span></th>}
            <th>Company</th><th>ARP proposes</th><th className="tb-w-confidence">Confidence</th><th className="tb-w-review">Decision</th>
          </tr></thead>
          <tbody>
            {found.map((r) => (
              <tr key={r.company_id} aria-selected={picked === r.company_id}>
                {editable && <td><input type="checkbox" aria-label={`Select ${r.name}`} checked={checked.has(r.company_id)} onChange={(e) => check(r.company_id, e.target.checked)} /></td>}
                <td className="tb-company"><button type="button" className="tl-pick" onClick={() => go(r.company_id)}><strong>{r.name}</strong></button></td>
                <td data-label="ARP proposes">{proposal(r)}</td>
                <td className="tb-w-confidence" data-label="Confidence">{hasConfidence(r) ? <ConfidenceBadge value={r.confidence} /> : "–"}</td>
                <td data-label="Decision">{decisionWord(r)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </>
      )}</ListWindow>
      {view && shownValues.length > 0 && <><h3>Is the value right?</h3><ValueTable rows={shownValues} view={view} picked={picked} checked={checked} onPick={go} onCheck={editable ? check : undefined} /></>}
      {view && show === "values" && touched.length === 0 && <p className="muted">Nothing here.</p>}
      {show === "needs" && open.length === 0 && needValues.length === 0 && !isLong(rows.length) && <p className="muted">Nothing needs a decision.</p>}

      <Section title="Clear results">
        <p className="muted">You approve these too, a whole group at a time.</p>
        {(clear.data ?? []).filter((g): g is Extract<typeof g, { companies: unknown }> => "companies" in g && g.companies.length > 0).map((g) => (
          <Group key={g.group} group={g} editable={editable} busy={approveGroup.isPending} seeing={seeing === g.group} rows={rows}
            onSee={() => setSeeing(seeing === g.group ? null : g.group)} onApprove={(ids, approved) => approveGroup.mutate({ ids, approved })}
            onCorrect={(id) => { go(id); setOverriding(true); }} />
        ))}
        {view && (clear.data ?? []).filter((g): g is Extract<typeof g, { items: unknown }> => "items" in g && g.items.length > 0).map((g) => (
          <ValuesGroup key={g.group} group={g} view={view} editable={editable} busy={approveValues.isPending} seeing={seeing === g.group}
            onSee={() => setSeeing(seeing === g.group ? null : g.group)} onApprove={(pairs, approved) => approveValues.mutate({ pairs, approved })} />
        ))}
        {without > 0 && <p className="muted">{count(without, "company has", "companies have")} no report. {without === 1 ? "It is" : "They are"} not part of the list.</p>}
      </Section>

      {decisions === 0 && clearOpen === 0 && (
        <table className="tb-table" aria-label="What you decided">
          <thead><tr><th>Approved</th><th>Overridden</th><th>Rejected</th></tr></thead>
          <tbody><tr><td>{done.approved}</td><td>{done.overridden}</td><td>{done.rejected}</td></tr></tbody>
        </table>
      )}

      {row && (
        <SidePanel title={row.name} onClose={() => { close(); setOverriding(false); setNote(""); }}>
          <p>ARP proposes: {proposal(row)}.{hasConfidence(row) && ` Confidence ${Math.round(row.confidence * 100)}%.`}</p>
          {row.decided_by && <p>{row.decision === "left_out" ? "Rejected" : "Approved"} by {row.decided_by}{row.note ? `: “${row.note}”` : "."}</p>}
          {row.correction && <p>Overridden by {row.correction.by}: from {EXPOSURE[row.correction.before]} to {EXPOSURE[row.rating]}. Reason: “{row.correction.reason}”</p>}
          <RatingEvidence rating={row} reason="Why it is here" />
          <HowLinked rating={row} />
          {way && <><h3>Steps</h3><Way company={way} withFilters={entries.some((c) => c.stopped_at === "filters")} /></>}
          {editable && (overriding
            ? <Override key={row.company_id} row={row} busy={busy} onSave={(level, reason) => record.mutate({ row, verdict: { kind: "override", level, reason } })} onCancel={() => setOverriding(false)} />
            : <>
              <Field label="Note"><textarea rows={3} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></Field>
              {!hasLevel(row) && <p className="muted">{NO_LEVEL}</p>}
              <div className="tb-actions">
                <button type="button" disabled={busy || !canApprove(row)} aria-keyshortcuts="A" onClick={() => verdict("approve")}><Icon name="Approve" />Approve <kbd>A</kbd></button>
                <button type="button" className="secondary" disabled={busy} aria-keyshortcuts="E" onClick={() => setOverriding(true)}><Icon name="Edit" />Override <kbd>E</kbd></button>
                <button type="button" className="secondary" disabled={busy} aria-keyshortcuts="R" onClick={() => verdict("reject")}><Icon name="Reject" />Reject <kbd>R</kbd></button>
              </div>
            </>)}
        </SidePanel>
      )}
      {valueRow && view && (
        <ValuePanel row={valueRow} view={view} editable={editable} busy={busy} overriding={overriding} note={note} error={recordValue.error}
          onNote={setNote} onOverriding={setOverriding} onVerdict={(v) => recordValue.mutate({ row: valueRow, verdict: v })} onClose={() => { close(); setOverriding(false); setNote(""); }} />
      )}
      <Toast said={said} onGone={() => setSaid(null)} />
    </div>
    </StepPage>
  );
}

const VERB = { approve: "Approved", reject: "Rejected", override: "Overridden" } as const;
const VALUE_VERB = { approve: "Approved", reject: "Rejected", correct: "Overridden" } as const;

/** The level a person chooses for a company, and why; the reason has to be given. */
function Override({ row, busy, onSave, onCancel }: { row: CompanyRating; busy: boolean; onSave: (level: Level, reason: string) => void; onCancel: () => void }) {
  const [level, setLevel] = useState<Level | "">(hasLevel(row) ? (levelOf(row) as Level) : "");
  const [reason, setReason] = useState("");
  return (
    <>
      <Field label="Level">
        <select value={level} onChange={(e) => setLevel(e.target.value as Level | "")}>
          {level === "" && <option value="" disabled>Choose a level</option>}
          {LEVELS.map((t) => <option key={t} value={t}>{EXPOSURE[t]}</option>)}
        </select>
      </Field>
      <Field label="Why?"><textarea rows={3} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} /></Field>
      <div className="tb-actions">
        <button type="button" disabled={busy || !level || !reason.trim()} aria-busy={busy} onClick={() => level && onSave(level, reason.trim())}><Icon name="Save" />Save override</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </>
  );
}

/** One group of clear results: its sentence, its number, the companies on request, and the approval of all of them. */
function Group({ group, rows, editable, busy, seeing, onSee, onApprove, onCorrect }: {
  group: ClearGroup; rows: CompanyRating[]; editable: boolean; busy: boolean; seeing: boolean; onSee: () => void; onApprove: (ids: string[], approved: boolean) => void; onCorrect: (id: string) => void;
}) {
  const waiting = group.companies.filter((c) => !c.approved_by);
  const approved = group.companies.find((c) => c.approved_by);
  const everyone = waiting.length === 0;
  const name = GROUP_NAMES[group.group];
  return (
    <div className="tl-group" data-box="card">
      <div className="tb-actions">
        <h3>{name}: {group.companies.length}</h3>
        <button type="button" className="secondary" aria-expanded={seeing} onClick={onSee}>See them</button>
        {editable && !everyone && <button type="button" disabled={busy} aria-busy={busy} onClick={() => onApprove(waiting.map((c) => c.company_id), true)}>Approve all {waiting.length}</button>}
        {everyone && approved && <>
          <span>Approved by {approved.approved_by} at {time(approved.approved_at)}</span>
          {editable && <button type="button" className="secondary" disabled={busy} onClick={() => onApprove(group.companies.map((c) => c.company_id), false)}><Icon name="Undo" />Undo</button>}
        </>}
      </div>
      <p className="muted">{GROUP_TEXTS[group.group]}</p>
      {seeing && (
        <ul className="tl-group-list">
          {group.companies.map((c) => {
            const r = rows.find((x) => x.company_id === c.company_id);
            return (
              <li key={c.company_id}>
                <span>{c.name}</span>
                {r && <span className="muted">{proposal(r)}</span>}
                {editable && <button type="button" className="secondary" aria-label={`Correct ${c.name}`} onClick={() => onCorrect(c.company_id)}><Icon name="Edit" />Correct</button>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

const time = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "");
