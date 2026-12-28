import { useMemo, useState } from "react";
import { ScreenHead } from "../../../components/ScreenHead";
import type { Similarity } from "./api";
import { byLine, groupsOf, lineName, mostSimilar, pair, type Group, type Meaning, type Risks } from "./model";
import { Pick, Seg, riskHref } from "./parts";
import { GroupsDrawing, MatrixDrawing, TreeDrawing, type Chosen } from "./SimilarDrawings";
import { boxes, network } from "./similarLayout";

type View = "net" | "tree" | "matrix" | "groups" | "table";
const WHY: Record<Meaning, string> = {
  wording: "Companies describe them in similar words.",
  naming: "Companies that name one also name the other, more often than chance would give. Chance takes into account how common each risk is and how many risks a company names.",
  line: "They act on the same line of the calculation. If you add them up, check that nothing counts twice.",
};
const VIEWS: [View, string][] = [["net", "Network"], ["tree", "Tree"], ["matrix", "Matrix"], ["groups", "Groups"], ["table", "Table"]];
const NOT_BY_LINE: View[] = ["tree", "matrix"];

/** Which risks belong together. What "similar" means is the person's choice; the categories stay as they are. */
export function SimilarRisks({ risks, first }: { risks: Risks; first?: string }) {
  const [meaning, setMeaning] = useState<Meaning>("wording");
  const [count, setCount] = useState(7);
  const [area, setArea] = useState("");
  const [wanted, setView] = useState<View>("net");
  const [most, setMost] = useState(60);
  const [picked, setPicked] = useState(() => Math.max(0, risks.at.get(first ?? "") ?? risks.named.reduce((best, c, i, all) => (c.length > all[best].length ? i : best), 0)));
  const similarity = meaning === "naming" ? risks.naming : risks.wording;
  if (!similarity) return <div className="tb-page"><ScreenHead title="Similar risks" /><p>Too few companies were collected to compare the risks. Collect more in <a href="#/risks">Collection</a>.</p></div>;
  const view = meaning === "line" && NOT_BY_LINE.includes(wanted) ? "net" : wanted;
  const chosen: Chosen = { risks, picked, onPick: setPicked, lit: (i) => !area || risks.categories[i].area === area };
  return (
    <div className="tb-page">
      <ScreenHead title="Similar risks" lead="What belongs together? You choose what “similar” means. The categories stay as they are." />
      <div className="cr-controls">
        <Seg label="Similar means" options={[["wording", "Similar words"], ["naming", "Same companies"], ["line", "Same line of the model"]]} value={meaning} onChange={setMeaning} />
        {meaning !== "line" && <Seg label="Groups" options={[[4, "4"], [7, "7"], [10, "10"]]} value={count} onChange={setCount} />}
        <Pick label="Highlight" options={[["", "All areas"], ...risks.areas.map((a): [string, string] => [a, a])]} value={area} onChange={setArea} />
        <Seg label="Show" options={VIEWS.filter(([id]) => meaning !== "line" || !NOT_BY_LINE.includes(id))} value={view} onChange={setView} />
        {view === "net" && meaning !== "line" && <Seg label="Links" options={[[30, "Few"], [60, "Medium"], [120, "Many"]]} value={most} onChange={setMost} />}
      </div>
      <p className="muted">{WHY[meaning]}</p>
      <Shown chosen={chosen} similarity={similarity} meaning={meaning} count={count} view={view} most={most} />
      <Picked risks={risks} picked={picked} similarity={similarity} meaning={meaning} onPick={setPicked} />
      <p className="cr-foot">A group carries the names of the two risks in it that most companies name.</p>
    </div>
  );
}

function Shown({ chosen, similarity, meaning, count, view, most }: { chosen: Chosen; similarity: Similarity; meaning: Meaning; count: number; view: View; most: number }) {
  const { risks, picked } = chosen;
  const groups = useMemo(() => (meaning === "line" ? byLine(risks) : groupsOf(risks, similarity, Math.min(count, similarity.pairs.length))), [risks, similarity, meaning, count]);
  const drawn = useMemo(() => {
    if (view === "net" && meaning !== "line") return network(risks, groups, similarity, most);
    return view === "net" || view === "groups" ? boxes(risks, groups, similarity.positions) : null;
  }, [view, meaning, risks, groups, similarity, most]);
  if (view === "table") return <GroupTable risks={risks} groups={groups} onPick={chosen.onPick} />;
  if (view === "tree") return <TreeDrawing {...chosen} similarity={similarity} groups={groups} />;
  if (view === "matrix") return <MatrixDrawing {...chosen} similarity={similarity} groups={groups} strongest={meaning === "naming" ? 30 : 85} />;
  if (!drawn) return null;
  if (view === "groups") {
    const lines = meaning === "line" ? [] : mostSimilar(similarity, picked).map(({ other, value }) => ({ a: picked, b: other, value: Math.max(0, value) }));
    return <><GroupsDrawing {...chosen} drawn={{ ...drawn, links: lines }} groups={groups} label="Groups of similar risks" /><p className="muted">A larger circle means more companies. Lines lead to the most similar risks of the one you picked.</p></>;
  }
  const linked = new Set(drawn.links.flatMap(({ a, b }) => [a, b])), alone = risks.categories.length - linked.size;
  return (
    <>
      <GroupsDrawing {...chosen} drawn={drawn} groups={groups} hub={meaning === "line"} label="Network of similar risks" />
      <p className="muted">{meaning === "line" ? "Every risk hangs on the line of the model it acts on."
        : `The ${drawn.links.length} strongest of ${risks.categories.length * (risks.categories.length - 1) / 2} possible links, from similarity ${drawn.links.at(-1)?.value ?? 0} up. A thicker line is a stronger link.${alone ? ` ${alone} risks have no link this strong.` : ""}`} Click a risk to follow its links.</p>
    </>
  );
}

const GroupTable = ({ risks, groups, onPick }: { risks: Risks; groups: Group[]; onPick: (i: number) => void }) => (
  <div className="tb-table-wrap">
    <table className="tb-table" aria-label="Groups of similar risks">
      <thead><tr><th className="cr-w-group">Group</th><th>Risks</th></tr></thead>
      <tbody>{groups.map(({ name, members }) => (
        <tr key={members[0]}><td><strong>{name}</strong></td><td>{members.map((i, k) => <span key={i}>{k > 0 && ", "}<button type="button" className="link-button" onClick={() => onPick(i)}>{risks.categories[i].name}</button></span>)}</td></tr>
      ))}</tbody>
    </table>
  </div>
);

function Picked({ risks, picked, similarity, meaning, onPick }: { risks: Risks; picked: number; similarity: Similarity; meaning: Meaning; onPick: (i: number) => void }) {
  const category = risks.categories[picked], naming = meaning === "naming" ? risks.naming : null;
  const mates = risks.categories.filter((c) => c.line === category.line).length - 1;
  return (
    <section className="tb-section cr-picked" aria-live="polite">
      <div className="tb-section-head"><h2>{category.name}</h2><a className="button-link" href={riskHref(category.key)}>Open this risk</a></div>
      {meaning === "line" ? <p>Acts on: {lineName(category.line).toLowerCase()}. {mates} other risks do the same.</p> : (
        <>
          <div className="tb-table-wrap">
            <table className="tb-table" aria-label={`Most similar to ${category.name}`}>
              <thead><tr><th>Most similar</th><th className="tb-number">Similarity</th>{naming ? <><th className="tb-number">Name both</th><th className="tb-number">By chance</th></> : <th>Area</th>}</tr></thead>
              <tbody>{mostSimilar(similarity, picked).map(({ other, value }) => (
                <tr key={other}>
                  <td><button type="button" className="link-button" onClick={() => onPick(other)}>{risks.categories[other].name}</button></td>
                  <td className="tb-number">{value}</td>
                  {naming ? <><td className="tb-number">{pair(naming.both, picked, other)}</td><td className="tb-number">{pair(naming.by_chance, picked, other)}</td></> : <td>{risks.categories[other].area}</td>}
                </tr>
              ))}</tbody>
            </table>
          </div>
          <p className="muted">100 would be the same, 0 no connection.{naming && " Once chance is taken out, the links are weak. They mostly show which sector a company is in."}</p>
        </>
      )}
    </section>
  );
}
