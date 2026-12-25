import { Icon } from "../Icon";
import { Combobox } from "../ui/Combobox";
import { Popover } from "../ui/Popover";

export type FilterGroup = { name: string; options: { value: string; label: string }[]; value: string | null; onChange: (value: string | null) => void;
  /** The options come from the server: the text typed is looked up there, and `searching` says the answer is not in yet. */
  onType?: (text: string) => void; searching?: boolean;
  /** What the list says while it holds no option; the default is for a text that matched nothing. */
  none?: string };

/** The one `Filter` button of a list head (spec research-workbench, slices 3 and 4): a box with a list per filter, and a chip
 * `<Group>: <label> ×` for every value chosen. */
export function FilterButton({ groups }: { groups: FilterGroup[] }) {
  const chosen = groups.flatMap((g) => {
    const o = g.options.find((x) => x.value === g.value);
    return o ? [{ g, label: o.label }] : [];
  });
  return (
    <>
      <Popover label={<><Icon name="Filter" />Filter</>} name="Filter">
        <div className="wb-filter-groups">
          {groups.map((g) => (
            <label key={g.name}>{g.name}
              <Combobox name={g.name} placeholder={`Any ${g.name.toLowerCase()}`} options={g.options} value={g.options.find((o) => o.value === g.value) ?? null} onChange={(o) => g.onChange(o?.value ?? null)} onType={g.onType} searching={g.searching} none={g.none} />
            </label>
          ))}
        </div>
      </Popover>
      {chosen.map(({ g, label }) => (
        <span key={g.name} className="wb-chip">
          {g.name}: {label}
          <button type="button" aria-label={`Remove ${g.name}: ${label}`} onClick={() => g.onChange(null)}>×</button>
        </span>
      ))}
    </>
  );
}
