import "../../../styles/widgets.css";
import "../../../styles/portfolios.css";
import "../../../styles/dataRelease.css";
import "../library/library.css";
import "../hub/hub.css";
import "./checks.css";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { API_BASE, downloadFile } from "../../../api/client";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { NoAccess } from "../hub/parts";
import { useHubAccess } from "../release/access";
import { HubPage, NotRead, Section } from "../release/parts";
import { reason } from "../master/queries";
import { MODEL_FILES, checksQuery, ruleQuery, startCheck, type ChecksState, type Rule } from "./api";
import { RulePage } from "./RulePage";
import { checkedLine, headingOf, num, resultOf, sinceOf } from "./text";
import { useChecks } from "./useChecks";

/** `#/checks` (spec data-checks): the six rules of the ontology with their last result; `#/checks/<rule id>` lists what breaks one. */
export function ChecksPage({ params }: { params: string[] }) {
  const { denied, query } = useChecks();
  if (denied) return <HubPage title="Data Checks"><NoAccess /></HubPage>;
  if (!query.data) return <HubPage title="Data Checks"><NotRead read={query} failed="ARP could not read the checks. The data has not changed." /></HubPage>;
  return params[0] ? <RulePage ruleId={params[0]} state={query.data} /> : <Rules state={query.data} />;
}

function Rules({ state }: { state: ChecksState }) {
  const { mayPrepare } = useHubAccess();
  const cache = useQueryClient();
  const [failure, setFailure] = useState("");
  const check = () => startCheck().then(() => { setFailure(""); return cache.invalidateQueries({ queryKey: checksQuery.queryKey }); }, (e: Error) => setFailure(reason(e)));
  return (
    <HubPage title="Data Checks">
      <div className="dr-status">
        <div><h2>{headingOf(state)}</h2><p>{checkedLine(state)}</p></div>
        <span className="wg-actions dc-actions">
          <ModelMenu />
          {mayPrepare && <WorkButton className="btn-primary" disabled={!!state.checking} onClick={check}><Icon name="Refresh" />Check now</WorkButton>}
        </span>
      </div>
      {failure && <p className="error-text" role="alert">{failure}</p>}
      {state.failed && <p className="error-text" role="alert">The last check did not finish. The results below are from the one before.</p>}
      <RuleTable state={state} level="error" title="Must always hold" text="A break is an error. It shows on the Overview until it is repaired. It does not stop a release." />
      <RuleTable state={state} level="gap" title="Should be filled" text="A gap is no error: ARP works without it, but shows less." />
    </HubPage>
  );
}

function RuleTable({ state, level, title, text }: { state: ChecksState; level: Rule["level"]; title: string; text: string }) {
  return (
    <Section title={title}>
      <p className="muted dc-intro">{text}</p>
      <table className="co-table dh-table dc-rules phone-rows">
        <caption className="visually-hidden">{title}</caption>
        <thead><tr><th scope="col">Rule</th><th scope="col" className="r">Checked</th><th scope="col">Result</th><th scope="col">Since the last check</th><th scope="col"><span className="visually-hidden">Look</span></th></tr></thead>
        <tbody>
          {state.rules.map((rule, index) => rule.level === level && <RuleRow key={rule.id} rule={rule} index={index} state={state} />)}
        </tbody>
      </table>
    </Section>
  );
}

function RuleRow({ rule, index, state }: { rule: Rule; index: number; state: ChecksState }) {
  const go = useNavigate();
  const result = resultOf(rule, index, state);
  // A gap that is met may still have gaps a person accepted: they are under Look.
  const accepted = useQuery({ ...ruleQuery(rule.id), enabled: rule.level === "gap" && rule.count === 0 }).data?.accepted.length ?? 0;
  const open = !state.checking && ((rule.count ?? 0) > 0 || accepted > 0);
  const to = () => go(`/checks/${rule.id}`);
  return (
    <tr {...(open ? { "data-rule": rule.id, onClick: (e: React.MouseEvent) => { if (!(e.target as HTMLElement).closest("a, button")) to(); } } : { "data-still": "" })}>
      <td data-name>{open ? <button type="button" className="link-button" onClick={to}>{rule.title}</button> : rule.title}</td>
      <td className="r" data-label="Checked">{rule.of === null ? "–" : `${num(rule.of)} ${rule.counted}`}</td>
      <td data-label="Result"><ResultText tone={result.tone} text={result.text} /></td>
      <td data-label="Since the last check">{result.tone === "run" || result.tone === "wait" ? "" : <span className={sinceOf(rule) === "No change" ? "muted" : undefined}>{sinceOf(rule)}</span>}</td>
      <td data-do>{open && <button type="button" className="secondary" aria-label={`Look: ${rule.title}`} onClick={to}>Look</button>}</td>
    </tr>
  );
}

function ResultText({ tone, text }: { tone: ReturnType<typeof resultOf>["tone"]; text: string }) {
  if (tone === "kept") return <span className="dc-ok"><Icon name="Approve" />{text}</span>;
  if (tone === "run") return <span className="dh-status" data-tone="run"><span className="loading">{text}</span></span>;
  if (tone === "wait" || tone === "none") return <span className="muted">{text}</span>;
  return <span className="dh-status" data-tone={tone === "error" ? "person" : undefined}>{text}</span>;
}

/** The three files `arp ontology export` writes, as a download. */
function ModelMenu() {
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState("");
  const get = async (file: string) => {
    setOpen(false);
    try { await downloadFile(`${API_BASE}/api/data-hub/checks/model/${file}`, `arp-${file}`); setFailure(""); } catch (e) { setFailure(reason(e as Error)); }
  };
  return (
    <span className="dc-menu-at" onKeyDown={(e) => e.key === "Escape" && setOpen(false)} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
      <button type="button" className="secondary" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(!open)}><Icon name="Download" />Download model</button>
      {open && (
        <span className="dc-menu" role="menu">
          {MODEL_FILES.map(({ file, name, text }) => <button key={file} type="button" role="menuitem" onClick={() => void get(file)}><b>{name}</b><small>{text}</small></button>)}
        </span>
      )}
      {failure && <span className="error-text" role="alert">{failure}</span>}
    </span>
  );
}
