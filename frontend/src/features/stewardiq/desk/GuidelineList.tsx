import { Count } from "../../../components/Count";
import { useContext, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PanelHideContext } from "../../../lib/contextPanel";
import { sameInAll } from "../../../lib/columns";
import { useMe } from "../../../lib/reviewer";
import { useAddressListSearch } from "../../../lib/useListSearch";
import { factName } from "../proxybeacon/reviews";
import { Switch } from "../voting/Switch";
import { ExpectationPanel } from "./ExpectationPanel";
import { GUIDELINES, KIND, rowsOf, type Guidelines, type Kinds, type Row } from "./standards";
import { useThemeNames } from "./standardsApi";
import { VotingPanel } from "./VotingPanel";

type TableProps = { rows: Row[]; openId: string | null; onOpen: (id: string) => void };

/** Beside an open panel the kind gives its place to the sentence. A theme is named at its first row; the rows come theme by theme. */
function GuidelineTable({ rows, openId, onOpen }: TableProps) {
  const names = useThemeNames();
  const theme = (row: Row) => (row.theme ? names[row.theme] : "No theme");
  const { shown, search } = useAddressListSearch(rows, (r) => [theme(r), r.text, KIND[r.kind], r.checkedWith].join(" "), "Search guidelines", true);
  const showKind = !openId && !sameInAll(rows, (r) => r.kind);
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Guidelines">
        <table className="co-table dk-table dk-guidelines">
          <thead><tr><th scope="col">Theme</th><th scope="col">Guideline</th>{showKind && <th scope="col" className="dk-wide">Kind</th>}<th scope="col">Checked with</th><th scope="col" className="r">Not met</th></tr></thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={r.id} aria-selected={r.id === openId || undefined} onClick={() => onOpen(r.id)}>
                <td>{i > 0 && theme(shown[i - 1]) === theme(r) ? <span className="visually-hidden">{theme(r)}</span> : theme(r)}</td>
                <td className="dk-of"><button type="button" className="link-button">{r.text}</button></td>
                {showKind && <td className="dk-wide">{KIND[r.kind]}</td>}
                <td>{r.checkedWith ?? <span className="muted">Not linked yet</span>}</td>
                <td className="r dk-count">{r.notMet}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && <p className="muted">No guideline matches.</p>}
    </div>
  );
}

/** How we vote and what we expect, in one list; `?open=` names the one whose panel is open. */
export function GuidelineList({ guidelines }: { guidelines: Guidelines }) {
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState<Kinds>("all");
  const hidePanel = useContext(PanelHideContext);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const rows = rowsOf(guidelines, factName);
  const count = (of: Row["kind"]) => rows.filter((r) => r.kind === of).length;
  const openId = params.get("open");
  // The address keeps what else it holds, the search `q` first.
  const open = (id: string | null) => setParams((p) => { const next = new URLSearchParams(p); if (id) next.set("open", id); else next.delete("open"); return next; }, { replace: true });
  const close = () => { open(null); hidePanel(); };
  const voting = guidelines.voting.find((g) => g.id === openId);
  const expectation = guidelines.expectations.find((e) => e.id === openId);
  return (
    <>
      <div className="pf-filters dk-bar">
        <Switch label="Kind" options={{ all: <>All<Count n={rows.length} /></>, voting: <>Voting guidelines<Count n={count("voting")} /></>, expectation: <>Engagement expectations<Count n={count("expectation")} /></>, unlinked: <>Not linked<Count n={rows.filter((r) => !r.checkedWith).length} /></> }} value={kind} onChange={setKind} />
        <span className="pf-end wg-actions">{mayChange && <a className="wg-button" href={`${GUIDELINES}/new`}>Add expectation</a>}</span>
      </div>
      <GuidelineTable rows={rows.filter((r) => kind === "all" || (kind === "unlinked" ? !r.checkedWith : r.kind === kind))} openId={voting || expectation ? openId : null} onOpen={open} />
      <p className="muted">{guidelines.held === null ? "You may not see holdings." : `“Not met” counts the ${guidelines.held.toLocaleString("en")} companies we hold. Companies without a value are not counted.`}</p>
      {voting && <VotingPanel key={voting.id} guideline={voting} guidelines={guidelines} onClose={close} />}
      {expectation && <ExpectationPanel key={expectation.id} expectation={expectation} guidelines={guidelines} mayChange={mayChange} onClose={close} />}
    </>
  );
}
