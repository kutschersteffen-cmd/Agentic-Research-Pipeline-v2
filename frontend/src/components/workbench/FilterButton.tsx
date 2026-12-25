import { Popover } from "../ui/Popover";

export type FilterGroup = { name: string; options: { value: string; label: string }[]; value: string | null; onChange: (value: string | null) => void };

/** The one `Filter` button of a list head (spec research-workbench, slices 3 and 4): a box with a radio group per filter, and a chip
 * `<Group>: <label> ×` for every value chosen. */
export function FilterButton({ groups }: { groups: FilterGroup[] }) {
  const chosen = groups.flatMap((g) => {
    const o = g.options.find((x) => x.value === g.value);
    return o ? [{ g, label: o.label }] : [];
  });
  return (
    <>
      <span className="wb-filter">
        <Popover label="Filter">
          <div className="wb-filter-groups">
            {groups.map((g) => (
              <fieldset key={g.name}>
                <legend>{g.name}</legend>
                {g.options.map((o) => (
                  <label key={o.value}>
                    <input type="radio" name={g.name} checked={g.value === o.value} onChange={() => g.onChange(o.value)} />
                    {o.label}
                  </label>
                ))}
              </fieldset>
            ))}
          </div>
        </Popover>
      </span>
      {chosen.map(({ g, label }) => (
        <span key={g.name} className="wb-chip">
          {g.name}: {label}
          <button type="button" aria-label={`Remove ${g.name}: ${label}`} onClick={() => g.onChange(null)}>×</button>
        </span>
      ))}
    </>
  );
}
