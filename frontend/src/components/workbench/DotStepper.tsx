/** `href`: the step is a link (a flow's steps in the list pane); `onSelect`: it is a button (a run's model calls). */
export type DotStep = { label: string; state: "done" | "now" | "wait" | "idle"; href?: string; onSelect?: () => void };

/** Every step sequence and every progress display of the workbench (spec research-workbench, decision 8): the `hub-mark` squares,
 * vertical in the list pane, `horizontal` inline. The current step carries `aria-current="step"`. */
export function DotStepper({ steps, horizontal = false }: { steps: DotStep[]; horizontal?: boolean }) {
  return (
    <ol className={horizontal ? "dot-stepper dot-stepper-row" : "dot-stepper"}>
      {steps.map((s, i) => (
        <li key={`${i}:${s.label}`} aria-current={s.state === "now" ? "step" : undefined}>
          <span className={`hub-mark hub-mark-${s.state}`} aria-hidden="true" />
          {s.href ? <a href={s.href}>{s.label}</a> : s.onSelect ? <button type="button" className="link-button" onClick={s.onSelect}>{s.label}</button> : s.label}
        </li>
      ))}
    </ol>
  );
}
