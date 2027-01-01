import { HoldButton } from "../../../components/ui/HoldButton";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { errorDetail } from "../proxybeacon/votes";
import { Switch } from "../voting/Switch";
import { FORMATS, caseStudyApi, caseStudyKeys, isEditor, problemLine, releaseBlock, type CaseStudyState, type Format, type Naming, type StoredVersion } from "./caseStudies";
import { Icon } from "../../../components/Icon";
import { lastError } from "../../../lib/storing";

const NAMINGS: Record<Naming, string> = { named: "Yes", anonymous: "Without name" };

/** `May we name the company?`: the answer decides which version is shown, downloaded and used in reports. */
function NamingChoice({ state }: { state: CaseStudyState }) {
  const me = useMe();
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (naming: Naming) => caseStudyApi.naming(state.issue_id, naming),
    onSuccess: (naming) => {
      qc.setQueryData<CaseStudyState>(caseStudyKeys.one(state.company_id, state.issue_id), (old) => old && { ...old, naming });
      void qc.invalidateQueries({ queryKey: caseStudyKeys.list });
    },
  });
  return (
    <section>
      <h3>May we name the company?</h3>
      {isEditor(me) ? <Switch label="May we name the company?" options={NAMINGS} value={state.naming} onChange={(naming) => save.mutate(naming)} /> : <p>{NAMINGS[state.naming]}</p>}
      {save.isError && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
    </section>
  );
}

function Release({ state, anonymous }: { state: CaseStudyState; anonymous: boolean }) {
  const me = useMe();
  const qc = useQueryClient();
  const key = caseStudyKeys.one(state.company_id, state.issue_id);
  const slot = anonymous ? state.anonymous : state.named;
  const [checked, setChecked] = useState(false);
  const done = (next: CaseStudyState) => {
    qc.setQueryData(key, next);
    void qc.invalidateQueries({ queryKey: caseStudyKeys.list });
  };
  // A release refused because the text changed meanwhile: read the case study again, so the next click has the new hash.
  const release = useMutation({
    mutationFn: () => caseStudyApi.release(state.company_id, state.issue_id, { content_sha256: slot.content_sha256, anonymous, identity_checked: checked }),
    onSuccess: done,
    onError: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const withdraw = useMutation({ mutationFn: () => caseStudyApi.withdraw(state.company_id, state.issue_id, anonymous), onSuccess: done });
  const download = useMutation({ mutationFn: (f: Format) => caseStudyApi.file(state.company_id, state.issue_id, f, anonymous) });
  const released = slot.released;
  const current = released?.content_sha256 === slot.content_sha256; // nothing to release again
  const block = releaseBlock(me, state.authors, slot.problems);
  const error = lastError(release, withdraw, download);
  return (
    <section>
      <h3>Release and download</h3>
      {released ? <p>Released on {dayMonth(released.at)} by {released.by}.</p> : <p className="muted">Not released.</p>}
      {released?.record_changed && <p className="cs-gap" role="note">The record has changed since the release.</p>}
      {released && !current && <p className="cs-gap" role="note">The text was changed after the release. The files hold the released version.</p>}
      {current ? <p className="muted">The released version is the current text.</p> : block ? <p className="muted">{block}</p> : (
        <>
          {anonymous && <label className="cs-check"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />I checked that nothing in the text points to the company</label>}
          <HoldButton className="btn-primary" disabled={release.isPending || (anonymous && !checked)} aria-busy={release.isPending} onHold={() => release.mutate()}>Release</HoldButton>
        </>
      )}
      {released && me?.role === "approver" && <button type="button" className="wg-button" disabled={withdraw.isPending} aria-busy={withdraw.isPending} onClick={() => withdraw.mutate()}>Withdraw the release</button>}
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      <span className="cs-actions" role="group" aria-label="Download">
        {FORMATS.map(([f, label]) => (
          <button key={f} type="button" className="wg-button" disabled={!released || download.isPending} aria-busy={download.isPending} title={released ? undefined : "Release it first"} onClick={() => download.mutate(f)}>{label}</button>
        ))}
      </span>
    </section>
  );
}

/** What stands beside a case study: its versions, whether it names the company, problems, release and files. `shown` is the number
 * of the version on the page. */
export function CaseStudyPanel({ state, versions, shown, onShow }: {
  state: CaseStudyState; versions: Pick<StoredVersion, "version" | "at" | "cause">[]; shown: number; onShow: (version: number) => void;
}) {
  const { problems } = state[state.naming];
  const isNewest = shown === versions.at(-1)?.version; // only that one is released and has problems to fix
  return (
    <div className="dk-profile cs-panel">
      {isNewest && (
        <section>
          <h3>Before release</h3>
          {problems.length === 0 ? <p className="cs-ok"><Icon name="Done" />Nothing is missing.</p> : <ul className="cs-problems">{problems.map((p, i) => <li key={i} className="dk-amber"><Icon name="Alert" />{problemLine(p)}</li>)}</ul>}
        </section>
      )}
      {isNewest && <Release key={state.naming} state={state} anonymous={state.naming === "anonymous"} />}
      <NamingChoice state={state} />
      <section>
        <h3>Versions</h3>
        <ol className={versions.length > 10 ? "cs-versions scroll-box" : "cs-versions"}>
          {versions.toReversed().map((v) => (
            <li key={v.version}><button type="button" aria-current={v.version === shown || undefined} onClick={() => onShow(v.version)}><b>Version {v.version}</b><small>{dayMonth(v.at)}, {v.cause}</small></button></li>
          ))}
        </ol>
      </section>
      <p className="muted">Approved reports keep the version they were approved with.</p>
    </div>
  );
}
