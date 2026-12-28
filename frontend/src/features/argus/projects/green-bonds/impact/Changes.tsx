import { useState } from "react";
import { LoadError } from "../../../../../components/LoadError";
import { dayMonth } from "../../../../../lib/issuer360";
import type { Project } from "../../../../../types";
import { Figure } from "../../ProjectOverview";
import { SearchList } from "../../SearchList";
import { useChanges, type BondChange, type Comparison } from "./impactApi";
import { listHref, type Chosen } from "./ListPicker";
import { amountText, millions, shareText, signed, STATES } from "./words";

type Kind = BondChange["change"];
const KINDS: [Kind, string][] = [["new", "New"], ["gone", "Gone"], ["changed", "Other amount held"], ["same", "Same amount held"]];
const kindName = Object.fromEntries(KINDS) as Record<Kind, string>;
const nominal = (b: BondChange, value: number | null) => (value === null ? "–" : `${b.currency} ${millions(value)}`);

function Groups({ groups }: { groups: Comparison["groups"] }) {
  return (
    <table className="plain-table">
      <thead><tr><th scope="col">Bonds</th><th scope="col" className="gbo-num">Number</th><th scope="col" className="gbo-num">Effect, t a year</th></tr></thead>
      <tbody>
        {groups.map((g) => (
          <tr key={g.change}><td>{kindName[g.change]}{g.change === "same" && <small className="muted gbo-under">The effect comes from exchange rates</small>}</td><td className="mono gbo-num">{g.bonds}</td><td className="mono gbo-num">{signed(g.avoided)}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

function Bonds({ project, chosen, data }: { project: Project; chosen: Chosen; data: Comparison }) {
  const [kind, setKind] = useState<Kind>("new");
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  return (
    <>
      <div className="seg" role="group" aria-label="Kind of change">
        {KINDS.filter(([k]) => k !== "same").map(([k, label]) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>{label}</button>)}
      </div>
      <SearchList key={kind} label={`Bonds: ${kindName[kind].toLowerCase()}`} items={data.bonds.filter((b) => b.change === kind)} text={(b) => `${b.name} ${b.issuer ?? ""} ${b.isin ?? ""}`}>
        {(shown) => shown.length === 0 ? <p className="muted">None.</p> : (
          <table className="plain-table gbo-table">
            <thead><tr><th scope="col">Bond</th><th scope="col" className="gbo-num aprj-wide-only">Before</th><th scope="col" className="gbo-num">After</th><th scope="col" className="gbo-num">Avoided CO₂, t a year</th><th scope="col" className="aprj-wide-only">Status</th></tr></thead>
            <tbody>
              {shown.map((b) => {
                const avoided = kind === "gone" ? b.avoided_before : b.avoided_after;
                return (
                  <tr key={b.security_id}>
                    <td><span className="gbo-name"><a href={listHref(project, "results", at, { bond: b.security_id })}>{b.name}</a><small className="muted mono">{b.isin}</small></span></td>
                    <td className="mono gbo-num aprj-wide-only">{nominal(b, b.nominal_before)}</td>
                    <td className="mono gbo-num">{nominal(b, b.nominal_after)}</td>
                    <td className="mono gbo-num">{avoided === null ? "–" : amountText(avoided)}</td>
                    <td className="aprj-wide-only"><span data-need={kind === "gone" ? undefined : STATES[b.state].need}>{STATES[b.state].name}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </SearchList>
    </>
  );
}

/** Results → Changes: which bonds came, went or are held in another amount since an earlier list, and what that does to avoided CO₂. */
export function Changes({ project, chosen }: { project: Project; chosen: Chosen }) {
  const earlier = chosen.portfolio.dates.filter((d) => d.as_of_date < chosen.day);
  if (!chosen.before) return <p className="scr-empty">ARP has no list before {dayMonth(chosen.day)}. Add one in the overview to see what changed.</p>;
  return (
    <>
      <label className="field-label inline-label">Compared with
        <select value={chosen.before} onChange={(e) => { window.location.hash = listHref(project, "results", { portfolio: chosen.portfolio.portfolio_id, day: chosen.day }, { view: "changes", before: e.target.value }); }}>
          {earlier.map((d) => <option key={d.as_of_date} value={d.as_of_date}>{dayMonth(d.as_of_date)}</option>)}
        </select>
      </label>
      <Compared project={project} chosen={chosen} before={chosen.before} />
    </>
  );
}

function Compared({ project, chosen, before }: { project: Project; chosen: Chosen; before: string }) {
  const { data, error } = useChanges(chosen.portfolio.portfolio_id, before, chosen.day);
  if (error) return <LoadError what="The changes" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const unread = Math.max(1 - data.read_before, 1 - data.read_after);
  return (
    <>
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label={`Per EUR 1 million, ${dayMonth(before)}`} value={amountText(data.per_million_before)} />
        <Figure label={`Per EUR 1 million, ${dayMonth(chosen.day)}`} value={amountText(data.per_million_after)} />
        <Figure label="Change, t a year" value={signed(data.avoided_after - data.avoided_before)} />
        <Figure label="New bonds to read" value={String(data.to_read)} need={data.to_read > 0} />
      </dl>
      {unread > 0.1 && <p>Compare with care: reports were looked for on <span className="mono">{shareText(data.read_before)}</span> of the earlier portfolio and <span className="mono">{shareText(data.read_after)}</span> of the later one. Part of the change may come from figures nobody has read yet.</p>}
      <Groups groups={data.groups} />
      <Bonds project={project} chosen={chosen} data={data} />
    </>
  );
}
