import { useQuery } from "@tanstack/react-query";
import { LoadError } from "../../../components/LoadError";
import { toggledList } from "../../../lib/toggledList";
import { readyValuesQuery } from "./queries";
import type { Activity } from "./schemaStart";

/** `Ready-made values`: how a company is involved in one activity. The person names the activity and ticks what to ask about it. */
export function ReadyMade({ activity, onActivity }: { activity: Activity; onActivity: (activity: Activity) => void }) {
  const groups = useQuery(readyValuesQuery);
  const set = (patch: Partial<Activity>) => onActivity({ ...activity, ...patch });
  const values = groups.data?.flatMap((g) => g.values) ?? [];
  const recommended = values.filter((v) => v.recommended).map((v) => v.key);
  const chosen = activity.keys ?? recommended;
  const all = (text: string, keys: string[] | null) => <button type="button" className="link-button" onClick={() => set({ keys })}>{text}</button>;
  return (
    <>
      <div className="swb-form-pair">
        <label><span className="swb-label">Activity</span>
          <input type="text" placeholder="For example: heat pumps" value={activity.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label><span className="swb-label">Words for the activity</span>
          <input
            type="text" placeholder="As reports print them, separated by commas" value={activity.words} onChange={(e) => set({ words: e.target.value })}
            onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); /* a word is typed, the form is not done */ }}
          /></label>
      </div>
      {groups.isError && <LoadError what="The values" error={groups.error} />}
      {groups.data && (
        <div role="group" aria-label="Values">
          <div className="swb-ready-head"><span role="status">{chosen.length} of {values.length} values</span>{all("Recommended", null)}{all("All", values.map((v) => v.key))}{all("None", [])}</div>
          <div className="wb-scroll swb-ready">
            {groups.data.map((g) => (
              <fieldset key={g.key} className="swb-group">
                <legend>{g.name}</legend>
                {g.values.map((v) => (
                  <label key={v.key} className="swb-check">
                    <input type="checkbox" aria-label={v.name} checked={chosen.includes(v.key)} onChange={() => set({ keys: toggledList(chosen, v.key) })} />
                    <span>{v.name} <span className="muted">{v.meaning}</span></span>
                  </label>
                ))}
              </fieldset>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
