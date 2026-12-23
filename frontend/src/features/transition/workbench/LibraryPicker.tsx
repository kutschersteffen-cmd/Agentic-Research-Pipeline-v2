import { useState, type CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiMessage } from "../../../lib/apiError";
import { toggledList } from "../../../lib/toggledList";
import { MAX_PICKED, type Picked } from "./schemaStart";
import { activitySchema, useActivities, useLibrary } from "./queries";

const ACTIVITIES = "EU Taxonomy activities";

interface Item { id: string; name: string; code: string; words: string; picked: boolean; pick: () => void }

/** What is picked and how many fields it becomes; those of an activity are unknown until they are read. */
function pickedLine({ keys, activity }: Picked, activityFields: number | undefined): string {
  if (activity !== null) return activityFields ? `1 activity picked. It becomes ${activityFields} fields.` : "1 activity picked.";
  if (!keys.length) return "Nothing picked yet.";
  if (keys.length >= MAX_PICKED) return `${MAX_PICKED} indicators picked. That is the most one new schema can take.`;
  return keys.length === 1 ? "1 indicator picked. It becomes 1 field." : `${keys.length} indicators picked. They become ${keys.length} fields.`;
}

/** `Standard`, `Search` and the list to pick from, seven rows high. */
export function LibraryPicker({ picked, onPicked }: { picked: Picked; onPicked: (picked: Picked) => void }) {
  const [standard, setStandard] = useState<string | null>(null); // null: the first one, once the library is read
  const [search, setSearch] = useState("");
  const library = useLibrary();
  const chosen = standard ?? library.data?.frameworks[0]?.id ?? "";
  const ofTaxonomy = chosen === ACTIVITIES;
  const activities = useActivities(ofTaxonomy);
  const activityFields = useQuery({ ...activitySchema(picked.activity ?? 0), enabled: picked.activity !== null }).data?.fields.length;

  const all: Item[] = ofTaxonomy
    ? (activities.data?.activities ?? []).map((a) => ({
        id: String(a.id), name: a.name, code: a.obj, words: `${a.name} ${a.sector} ${a.objName} ${a.nace?.join(" ")}`, picked: picked.activity === a.id,
        pick: () => onPicked({ keys: [], activity: picked.activity === a.id ? null : a.id }),
      }))
    : (library.data?.indicators ?? []).filter((i) => i.fw === chosen).map((i) => ({
        id: i.key, name: i.name, code: i.code, words: `${i.name} ${i.code}`, picked: picked.keys.includes(i.key),
        pick: () => onPicked({ keys: toggledList(picked.keys, i.key), activity: null }),
      }));
  const shown = all.filter((item) => item.words.toLowerCase().includes(search.trim().toLowerCase()));
  const source = ofTaxonomy ? activities : library;
  const full = !ofTaxonomy && picked.keys.length >= MAX_PICKED;
  return (
    <>
      <div className="swb-form-pair">
        <label><span className="swb-label">Standard</span>
          <select value={chosen} onChange={(e) => { setStandard(e.target.value); setSearch(""); }}>
            {library.data?.frameworks.map((f) => <option key={f.id} value={f.id}>{f.short}</option>)}
            <option value={ACTIVITIES}>{ACTIVITIES}</option>
          </select></label>
        <label><span className="swb-label">Search</span>
          <input type="search" placeholder={ofTaxonomy ? "Search activities" : "Search indicators"} value={search} onChange={(e) => setSearch(e.target.value)} /></label>
      </div>
      <div className="wb-scroll wb-fixed swb-library" role="region" aria-label={ofTaxonomy ? "Activities" : "Indicators"} style={{ "--rows": 7 } as CSSProperties}>
        <table className="plain-table">
          <thead><tr><th scope="col">{ofTaxonomy ? "Activity" : "Indicator"}</th><th scope="col">{ofTaxonomy ? "Objective" : "Code"}</th></tr></thead>
          <tbody>
            {shown.map((item) => (
              <tr key={item.id} aria-selected={item.picked}>
                <td title={item.name}><label><input type="checkbox" checked={item.picked} disabled={full && !item.picked} onChange={item.pick} /> {item.name}</label></td><td>{item.code}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={2} className={source.isPending ? "muted loading" : "muted"}>{source.isPending ? "Loading…" : source.isError ? apiMessage(source.error) : "No match"}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted" role="status">{pickedLine(picked, activityFields)}</p>
    </>
  );
}
