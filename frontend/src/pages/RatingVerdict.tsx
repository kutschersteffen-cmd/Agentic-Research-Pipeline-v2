import { useContext, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { RatingHead } from "../components/rating/RatingHead";
import { Letter } from "../components/rating/shared";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { apiMessage } from "../lib/apiError";
import type { CompanyResult } from "../lib/ratingBoard";
import { appliedRules, companyName, companyVerdictHref, contributions, peers, verdictSentence } from "../lib/ratingVerdict";
import { useMe } from "../lib/reviewer";
import { useRatingVersion, type LoadedVersion } from "../lib/useRatingVersion";

/** The cited passage of one metric, on the paper card of the context panel. */
function Paper({ c }: { c: NonNullable<CompanyResult["indicators"][string]["citation"]> }) {
  return (
    <section className="rv-source" aria-label="Source">
      <div className="rv-source-bar"><span className="rv-source-doc">{c.title ?? c.doc_id ?? "Document"}</span><span>p. {c.page ?? "—"}</span></div>
      <div className="rv-page" data-box="paper"><p><mark className="rv-mark">{c.quote}</mark></p></div>
    </section>
  );
}

function OverrideForm({ id, v, company, letters, onDone }: { id: string; v: number; company: CompanyResult; letters: string[]; onDone: () => void }) {
  const [letter, setLetter] = useState(company.calc_letter ?? letters[0]);
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const client = useQueryClient();
  async function send() {
    setTried(true);
    if (!reason.trim()) return; // an override needs a reason: nothing is sent
    try {
      await api.proposeOverride(id, v, { issuer_ref: company.issuer_ref, letter, reason: reason.trim() });
      await client.invalidateQueries({ queryKey: ["rating-results", id] });
      onDone();
    } catch (e) {
      setError(apiMessage(e));
    }
  }
  return (
    <form className="rv2-override" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <label>Letter <select aria-label="Override letter" value={letter} onChange={(e) => setLetter(e.target.value)}>{letters.map((l) => <option key={l}>{l}</option>)}</select></label>
      <label>Reason <input type="text" aria-label="Override reason" value={reason} aria-invalid={tried && !reason.trim()} onChange={(e) => setReason(e.target.value)} placeholder="Why this letter" /></label>
      <button type="submit">Send override</button>
      <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      {tried && !reason.trim() && <span className="error-text" role="alert">An override needs a reason.</span>}
      {error && <span className="error-text" role="alert">{error}</span>}
    </form>
  );
}

function CompanyVerdict({ id, v, loaded, company }: { id: string; v: number; loaded: LoadedVersion; company: CompanyResult }) {
  const { rating, draft, results, names } = loaded;
  const me = useMe();
  const show = useContext(PanelShowContext);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [asked, setAsked] = useState<Record<string, number>>({});
  const [picked, setPicked] = useState<string | null>(null);
  const [overriding, setOverriding] = useState(false);

  // what-if: the typed numbers go to the server 300 ms after the last keystroke
  useEffect(() => {
    const t = setTimeout(() => setAsked(Object.fromEntries(Object.entries(inputs).filter(([, x]) => x !== "" && Number.isFinite(Number(x))).map(([f, x]) => [f, Number(x)]))), 300);
    return () => clearTimeout(t);
  }, [inputs]);
  const whatIf = useQuery({
    queryKey: ["rating-what-if", id, v, company.issuer_ref, asked], queryFn: () => api.ratingWhatIf(id, v, company.issuer_ref, asked),
    enabled: Object.keys(asked).length > 0,
  });

  const citation = picked ? company.indicators[picked]?.citation : null;
  const pickedName = picked ? (names[picked] ?? picked) : null; // a string, so the selection below is not rebuilt (and published) on every render
  const selection = useMemo<PanelSelection | null>(() => pickedName && citation?.quote
    ? { title: pickedName, detail: `${citation.title ?? "Document"} · p. ${citation.page ?? "—"}`, tabs: { source: <Paper c={citation} /> } }
    : null, [pickedName, citation]);
  useContextSelection(selection);

  const letters = draft.scale.bands.map((b) => b.letter);
  const steps = contributions(company, draft);
  const rules = appliedRules(company, draft, names);
  const { above, below } = peers(results, company.issuer_ref);
  const canPropose = me != null && me.role !== "viewer";
  const edited = Object.keys(inputs).length > 0;

  return (
    <>
      <div className="rv2-top">
        <div className="rv2-tile"><Letter scale={draft.scale} letter={company.letter} /><span className="mono">{company.score ?? "–"} of 100</span></div>
        {edited && whatIf.data && (
          <div className="rv2-tile rv2-what" aria-label="What if"><small>What if</small><Letter scale={draft.scale} letter={whatIf.data.letter} /><span className="mono">{whatIf.data.score ?? "–"} of 100</span></div>
        )}
        <div className="rv2-sentence">
          <p>{verdictSentence(company, draft, names)}</p>
          <p className="muted">{company.provisional ? "Provisional: " : ""}{company.coverage_pct} % of the metrics have a value. {company.override?.status === "proposed" && `Override ${company.override.letter} proposed by ${company.override.proposed_by}, waiting for approval.`}</p>
          {edited && <button type="button" className="secondary" onClick={() => { setInputs({}); setAsked({}); }}>Reset</button>}
        </div>
      </div>
      {whatIf.isError && <p className="error-text" role="alert">{apiMessage(whatIf.error)}</p>}

      <section className="rv2-section" aria-labelledby="rv2-wf">
        <h2 id="rv2-wf">From pillars to letter</h2>
        <ol className="rv2-wf" aria-label="Waterfall">
          {steps.map((p) => (
            <li key={p.id}><span>{p.name}</span><span className="rv2-track"><i style={{ left: `${p.start}%`, width: `${p.points}%` }} /></span><b className="mono">{p.points.toFixed(1)}</b></li>
          ))}
          <li data-total><span>Score</span><span className="rv2-track"><i style={{ left: 0, width: `${company.score ?? 0}%` }} /></span><b className="mono">{company.score ?? "–"}</b></li>
          {rules.map((r) => <li key={r.n} data-rule><span>Rule {r.n} · {r.text}</span><b className="mono">{r.from} → {r.to}</b></li>)}
        </ol>
      </section>

      <section className="rv2-section" aria-labelledby="rv2-trace">
        <h2 id="rv2-trace">Where each number comes from</h2>
        <div className="rv2-table rv2-trace">
          <table aria-label="Trace">
            <thead><tr><th scope="col">Pillar › theme › metric</th><th scope="col">Value</th><th scope="col">Points</th><th scope="col"><span className="visually-hidden">Source</span></th></tr></thead>
            {draft.pillars.map((p) => (
              <tbody key={p.id}>
                <tr className="rv2-group"><th scope="rowgroup" colSpan={2}>{p.name}</th><td className="mono" colSpan={2}>{company.pillars[p.id]?.score ?? "–"}</td></tr>
                {p.themes.map((t) => [
                  <tr key={t.id} className="rv2-group rv2-theme"><th scope="rowgroup" colSpan={2}>{p.name} › {t.name}</th><td className="mono" colSpan={2}>{company.pillars[p.id]?.themes[t.id] ?? "–"}</td></tr>,
                  ...t.metrics.map((m) => {
                    const ind = company.indicators[m.field_id];
                    const name = names[m.field_id] ?? m.field_id;
                    const numeric = m.rule.type === "scale" || m.rule.type === "rank";
                    return (
                      <tr key={m.field_id} aria-selected={picked === m.field_id}>
                        <th scope="row">{name}</th>
                        <td>{numeric
                          ? <input type="number" aria-label={`What if ${name}`} value={inputs[m.field_id] ?? (ind?.missing ? "" : String(ind?.value ?? ""))} placeholder="missing" onChange={(e) => setInputs({ ...inputs, [m.field_id]: e.target.value })} />
                          : <span className="mono">{ind?.missing || ind == null ? "missing" : typeof ind.value === "boolean" ? (ind.value ? "yes" : "no") : String(ind.value)}</span>}</td>
                        <td className="mono">{ind?.points == null ? "–" : `${ind.points} / ${ind.max_points}`}</td>
                        <td>{ind?.citation?.quote && <button type="button" className="rb-quiet" aria-label={`Source of ${name}`} onClick={() => { setPicked(m.field_id); show("source"); }}>source</button>}</td>
                      </tr>
                    );
                  }),
                ])}
              </tbody>
            ))}
          </table>
        </div>
      </section>

      <section className="rv2-section" aria-labelledby="rv2-peers">
        <h2 id="rv2-peers">Peers by score</h2>
        <ul className="rv2-peers">
          {[...above, company, ...below].map((p) => (
            <li key={p.issuer_ref} aria-current={p.issuer_ref === company.issuer_ref ? "true" : undefined}>
              <a href={companyVerdictHref(id, v, p.issuer_ref)}>{companyName(p)}</a><Letter scale={draft.scale} letter={p.letter} /><span className="mono">{p.score ?? "–"}</span>
            </li>
          ))}
        </ul>
      </section>

      {canPropose && (
        <section className="rv2-section" aria-label="Override">
          {overriding
            ? <OverrideForm id={id} v={v} company={company} letters={letters} onDone={() => setOverriding(false)} />
            : <button type="button" className="secondary" onClick={() => setOverriding(true)}>Propose override</button>}
        </section>
      )}
      <p className="muted">{rating.name} v{v}. Weights and bands are set by analysts, not calibrated.</p>
    </>
  );
}

/** `#/argus/ratings/{id}/v/{v}/company/{issuer_ref}`: why one company got its letter (spec rating-builder-2, slice 4). */
export function RatingVerdict({ ratingId, version, issuerRef }: { ratingId: string; version: number; issuerRef: string }) {
  const read = useRatingVersion(ratingId, version);
  const loaded = "loaded" in read ? read.loaded : null;
  const company = loaded?.results.companies.find((c) => c.issuer_ref === issuerRef);
  return (
    <section className="scr rv2">
      <RatingHead id={ratingId} v={version} name={loaded?.rating.name ?? null} here={company ? companyName(company) : "Verdict"}>
        {loaded && (
          <>
            <select aria-label="Company" value={company ? issuerRef : ""} onChange={(e) => { window.location.hash = companyVerdictHref(ratingId, version, e.target.value); }}>
              {!company && <option value="">Pick a company</option>}
              {loaded.results.companies.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{companyName(c)}</option>)}
            </select>
            <a className="button-link secondary" href={`#/argus/ratings/${encodeURIComponent(ratingId)}/v/${version}/approve`}>Approve screen</a>
          </>
        )}
      </RatingHead>
      {"state" in read && read.state === "loading" && <p className="muted" role="status">Loading…</p>}
      {"state" in read && read.state === "old" && <p className="scr-empty">This version uses the older single-level format, which has no verdict screen.</p>}
      {"state" in read && typeof read.state === "object" && <p className="error-text" role="alert">{read.state.error}</p>}
      {loaded && !company && <p className="scr-empty" role="alert">This rating does not cover that company. Pick another above.</p>}
      {loaded && company && <CompanyVerdict key={issuerRef} id={ratingId} v={version} loaded={loaded} company={company} />}
    </section>
  );
}
