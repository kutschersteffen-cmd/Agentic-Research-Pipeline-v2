import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { useDebounced } from "../../../lib/useDebounced";
import { CompanyForm } from "./CompanyForm";
import { companiesQuery, matchSecurity, readAgain, setAside, type Change, type Unmatched } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { Failure, NotRead, euros, plural } from "./Shared";
import { Icon } from "../../../components/Icon";

/** One security without a company: take the suggestion, choose or create a company, or set it aside. */
export function MatchPanel({ security, alike, onDone, onClose }: { security: Unmatched; alike: Unmatched[]; onDone: Done; onClose: () => void }) {
  const { suggestion } = security;
  const [step, setStep] = useState<"start" | "choose" | "create" | "aside">("start");
  const [also, setAlso] = useState(false);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (write: () => Promise<Change>) => write(),
    onSuccess: (change) => { onDone(`${change.title}.`, [change]); return readAgain(queryClient); },
  });
  const matchTo = (company_id: string) => save.mutate(() => matchSecurity({ security_id: security.security_id, company_id }));
  const go = (to: typeof step) => { save.reset(); setStep(to); };
  const back = <button type="button" className="wg-button" onClick={() => go("start")}><Icon name="Back" />Back</button>;
  return (
    <SidePanel title={security.name} tab="Match" onClose={onClose}>
      <div className="wg-edit">
        <dl className="pf-facts sm-figures">
          <div><dt>ISIN</dt><dd>{security.isin ?? "–"}</dd></div>
          {security.held_in.map((h) => <div key={h.portfolio}><dt>{h.portfolio}</dt><dd>{euros(h.value_eur)}</dd></div>)}
        </dl>
        {step === "start" && (
          <>
            {suggestion
              ? (
                <>
                  <section>
                    <h3>{suggestion.name}</h3>
                    <ul className="pf-contains">{suggestion.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                  </section>
                  <button type="button" className="wg-done" disabled={save.isPending} aria-busy={save.isPending} onClick={() => matchTo(suggestion.company_id)}>{`Match to ${suggestion.name}`}</button>
                </>
              )
              : <p className="muted">ARP found no company that clearly fits.</p>}
            <div className="wg-actions sm-actions">
              <button type="button" className="wg-button" onClick={() => go("choose")}>{suggestion ? "Choose another company" : "Choose a company"}</button>
              <button type="button" className="wg-button" onClick={() => go("create")}><Icon name="Add" />Create a company</button>
              <button type="button" className="wg-button" onClick={() => go("aside")}>No company needed</button>
            </div>
          </>
        )}
        {step === "choose" && <ChooseCompany busy={save.isPending} onChoose={matchTo} back={back} />}
        {step === "create" && <CompanyForm securityId={security.security_id} submit="Create and match" isin={security.isin ?? ""} onDone={onDone} onCancel={() => go("start")} />}
        {step === "aside" && (
          <>
            <p>It stays visible in its portfolios, without a company. The same holds for later files.</p>
            {alike.length > 0 && (
              <label className="pf-check"><input type="checkbox" checked={also} onChange={(e) => setAlso(e.target.checked)} />{`Also the ${plural(alike.length, "other security", "other securities")} of the kind ${security.asset_class} without a suggestion`}</label>
            )}
            <div className="wg-actions sm-actions">
              <button type="button" className="wg-done" disabled={save.isPending} aria-busy={save.isPending} onClick={() => save.mutate(() => setAside([security, ...(also ? alike : [])].map((s) => s.security_id)))}>Set aside</button>
              {back}
            </div>
          </>
        )}
        <Failure error={save.error} />
      </div>
    </SidePanel>
  );
}

function ChooseCompany({ busy, onChoose, back }: { busy: boolean; onChoose: (companyId: string) => void; back: React.ReactNode }) {
  const [typed, setTyped] = useState("");
  const [chosen, setChosen] = useState<{ company_id: string; name: string } | null>(null);
  const q = useDebounced(typed.trim(), 300);
  const query = useInfiniteQuery({ ...companiesQuery({ q, sector: "", country: "" }), enabled: q !== "" });
  const page = query.data?.pages[0];
  return (
    <>
      <label className="wg-field">Name, ISIN, LEI, CIK or ticker<input type="search" autoFocus value={typed} onChange={(e) => { setTyped(e.target.value); setChosen(null); }} /></label>
      {q !== "" && !page && <NotRead query={query} what="the companies" />}
      {q !== "" && page && page.rows.length === 0 && <p className="muted">{`No company for “${q}”.`}</p>}
      {q !== "" && page && page.rows.length > 0 && (
        <fieldset className="sm-choices">
          <legend className="visually-hidden">Company</legend>
          {page.rows.map((c) => (
            <label key={c.company_id}>
              <input type="radio" name="company" checked={chosen?.company_id === c.company_id} onChange={() => setChosen(c)} />
              <span>{c.name}<small>{[c.country, c.identifiers.find((i) => i.scheme === "ISIN" && !i.valid_to)?.value].filter(Boolean).join(", ")}</small></span>
            </label>
          ))}
          {page.total > page.rows.length && <p className="muted">{`The first ${page.rows.length} of ${page.total}. Type more to narrow them down.`}</p>}
        </fieldset>
      )}
      <div className="wg-actions sm-actions">
        <button type="button" className="wg-done" disabled={!chosen || busy} aria-busy={busy} onClick={() => chosen && onChoose(chosen.company_id)}>{chosen ? `Match to ${chosen.name}` : "Match"}</button>
        {back}
      </div>
    </>
  );
}
