import { WorkButton } from "../../../components/WorkButton";
import { useListSearch } from "../../../lib/useListSearch";
import { refusalOf, useStep } from "../release/api";
import { decideJump, type Jump, type LoadDetail } from "./api";

const FIGURE = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 });
const DECIDED = { true: "Kept", false: "Left out" };

/** The ESG values that changed at least five times over, each to keep or to leave out. */
export function Jumps({ load, mayDecide }: { load: Pick<LoadDetail, "load_id" | "jumps">; mayDecide: boolean }) {
  const { shown, search } = useListSearch(load.jumps, (j) => `${j.name} ${j.field}`, "Search values");
  const decide = useStep(({ jump, keep }: { jump: Jump; keep: boolean }) => decideJump(load.load_id, jump, keep));
  const choose = (jump: Jump, keep: boolean) => decide.mutateAsync({ jump, keep }).catch(() => undefined);
  return (
    <>
      {decide.isError && <p className="error-text" role="alert">{refusalOf(decide.error)}</p>}
      {search}
      <ul className="scroll-box dh-jumps" aria-label="Values that changed a lot">
        {shown.map((j) => (
          <li key={`${j.company_id} ${j.field_id}`}>
            <span><b>{j.name}</b><small>{j.field}: {FIGURE.format(j.before)} before, {FIGURE.format(j.now)} now{j.unit ? ` ${j.unit}` : ""}</small></span>
            {mayDecide ? (
              <span className="wg-actions">
                <WorkButton className="wg-button" aria-pressed={j.keep === true} disabled={decide.isPending} onClick={() => choose(j, true)}>Keep</WorkButton>
                <WorkButton className="wg-button" aria-pressed={j.keep === false} disabled={decide.isPending} onClick={() => choose(j, false)}>Leave out</WorkButton>
              </span>
            ) : j.keep != null && <span className="muted">{DECIDED[`${j.keep}`]}</span>}
          </li>
        ))}
      </ul>
    </>
  );
}
