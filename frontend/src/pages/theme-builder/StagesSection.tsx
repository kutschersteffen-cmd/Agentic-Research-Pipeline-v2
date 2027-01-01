import { memo, useMemo, useState } from "react";
import { ShowSwitch } from "../../components/charts/widget/Widget";
import { companiesHref } from "./address";
import { Failure, Loading, Section } from "./parts";
import { settingsLine, usesWays, same, OUTCOMES, OUTCOME_NAMES, dotUnit, dotsOf, fieldsOf, heldLines, keyText, layout, reasonLines, whyOf, withOutcome, wordsOf, HEIGHT, WIDTH, type Choice, type Field } from "./stagesLogic";
import { refOf, useProfiles, type FullScope, type RunView, type StageCompany, type Stages, type ThemeState } from "./themeApi";

const n = (x: number) => x.toLocaleString("en-US");

type Props = {
  theme: ThemeState; stages: Stages; run: RunView | null | undefined; choice: Choice | null; picked?: string;
  /** `open`: a click on a dot chooses the stage; only a second click on the button takes it back. */
  onChoose: (c: Choice, open?: boolean) => void; onPick: (companyId: string) => void;
};

/** One field of dots: the companies that got to the stage, the ones that go on in petrol, the ones that stop here in grey. A dot is one company, or `unit` of them. */
function Dots({ field, all, unit, picked, onPick, onChoose }: { field: Field; all: number; unit: number; picked?: string; onPick: Props["onPick"]; onChoose: Props["onChoose"] }) {
  const cells = useMemo(() => {
    const going = field.inside.filter((c) => c.stopped_at !== field.stage);
    let goIndex = 0;
    let stopIndex = 0;
    const goDots = dotsOf(going.length, unit);
    return layout(dotsOf(all, unit), goDots + dotsOf(field.out.length, unit), goDots).map((dot) => {
      const company: StageCompany | undefined = unit === 1 ? (dot.go ? going[goIndex] : field.out[stopIndex]) : undefined;
      if (dot.go) goIndex++; else stopIndex++;
      return { dot, company };
    });
  }, [all, unit, field]);
  return (
    <svg className="tb-dots" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${n(field.inside.length)} ${field.inside.length === 1 ? "company" : "companies"}, ${n(field.out.length)} of them stop here`}>
      {cells.map(({ dot, company }, k) => {
        const act = () => { if (company) onPick(company.company_id); if (!dot.go) onChoose({ kind: "stage", stage: field.stage }, true); };
        return (
          <g key={k}>
            {company && company.company_id === picked && <circle cx={dot.x} cy={dot.y} r={dot.r + 3} className="tb-ring" />}
            <circle cx={dot.x} cy={dot.y} r={dot.r} className={dot.go ? "tb-go" : "tb-stop"} onClick={dot.go && !company ? undefined : act}>
              {company && <title>{`${company.name}: ${whyOf(company)}`}</title>}
            </circle>
          </g>
        );
      })}
    </svg>
  );
}

const Chart = memo(function Chart({ fields, outs, total, unit, choice, picked, onChoose, onPick }: { fields: Field[]; outs: StageCompany[]; total: number; unit: number; choice: Choice | null; picked?: string; onChoose: Props["onChoose"]; onPick: Props["onPick"] }) {
  return (
    <div className="tb-flow" style={{ gridTemplateColumns: `repeat(${fields.length}, minmax(104px, 1fr)) minmax(150px, 190px)` }}>
      {fields.map((f) => (
        <div className="tb-field" key={f.stage}>
          <p className="tb-num"><b>{n(f.inside.length)}</b>{" "}<span>{f.words}</span></p>
          <Dots field={f} all={total} unit={unit} picked={picked} onPick={onPick} onChoose={onChoose} />
          {(f.out.length > 0 || f.held.length === 0) && (
            <button type="button" className="tb-drop" disabled={f.out.length === 0} aria-pressed={same(choice, { kind: "stage", stage: f.stage })} onClick={() => onChoose({ kind: "stage", stage: f.stage })}>
              <strong>{f.button}</strong>
              {reasonLines(f).map((line) => <span key={line}>{line}</span>)}
            </button>
          )}
          {f.held.length > 0 && (
            <button type="button" className="tb-drop" aria-pressed={same(choice, { kind: "held", stage: f.stage })} onClick={() => onChoose({ kind: "held", stage: f.stage })}>
              <strong>{f.heldButton}</strong>
              {heldLines(f).map((line) => <span key={line}>{line}</span>)}
            </button>
          )}
        </div>
      ))}
      <div className="tb-field">
        <p className="tb-num"><b>{n(outs.length)}</b>{" "}<span>{wordsOf("fit", outs.length)}</span></p>
        <div className="tb-cards">
          {OUTCOMES.map((o) => {
            const count = withOutcome(outs, o).length;
            return count > 0 && (
              <button key={o} type="button" className="tb-card" data-tone={o === "needs_person" ? "warn" : undefined} aria-pressed={same(choice, { kind: "outcome", outcome: o })} onClick={() => onChoose({ kind: "outcome", outcome: o })}>
                <b>{n(count)}</b>{" "}<span>{OUTCOME_NAMES[o]}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
});

function StageTable({ fields, choice, onChoose }: { fields: Field[]; choice: Choice | null; onChoose: Props["onChoose"] }) {
  return (
    <table className="tb-table phone-rows" aria-label="Stages">
      <thead><tr><th>Stage</th><th className="tb-number">Companies in</th><th className="tb-number">Dropped out</th><th>Why</th><th className="tb-number">Go on</th></tr></thead>
      <tbody>
        {fields.map((f) => (
          <tr key={f.stage}>
            <th scope="row">{f.name}</th>
            <td className="tb-number" data-label="Companies in">{n(f.inside.length)}</td>
            <td className="tb-number" data-label="Dropped out">{f.out.length ? <button type="button" className="link" aria-pressed={same(choice, { kind: "stage", stage: f.stage })} onClick={() => onChoose({ kind: "stage", stage: f.stage })}>{n(f.out.length)}</button> : 0}</td>
            <td data-label="Why">{f.out.length || f.held.length ? [...(f.out.length ? reasonLines(f) : []), ...(f.held.length ? [`${f.heldButton}: ${heldLines(f).join("; ")}`] : [])].join("; ") : "–"}</td>
            <td className="tb-number" data-label="Go on">{n(f.inside.length - f.out.length)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** "How the list came about": how many companies went into each stage, how many stopped there and why. A click chooses what the list below shows. */
export const StagesSection = memo(function StagesSection({ theme, stages, run, choice, picked, onChoose, onPick }: Props) {
  const [show, setShow] = useState<"chart" | "table">("chart");
  const profiles = useProfiles();
  const fields = useMemo(() => fieldsOf(stages.companies, stages.list_stored, usesWays(run?.settings)), [stages, run?.settings]);
  const outs = useMemo(() => stages.companies.filter((c) => c.outcome), [stages]);
  const total = stages.companies.length;
  const unit = dotUnit(total);
  const scope = stages.scope as FullScope | null;
  return (
    <Section title="How the list came about" actions={<ShowSwitch show={show} onShow={setShow} />}>
      {scope && (
        <p className="tb-settings-line">
          {settingsLine(scope, profiles.data ? profiles.data.find((p) => p.name === scope.profile) : null, run?.settings ? run.settings.search_words : null, run?.settings)}{" "}
          <a className="button-link secondary" href={companiesHref(refOf(theme))}>Change filters</a>
        </p>
      )}
      {show === "chart" ? <Chart fields={fields} outs={outs} total={total} unit={unit} choice={choice} picked={picked} onChoose={onChoose} onPick={onPick} /> : <StageTable fields={fields} choice={choice} onChoose={onChoose} />}
      <p className="muted">
        Before the verdict ARP picks up to {run?.settings?.passages ?? 12} passages per activity. One model call argues for the company, one against, a third decides. Then ARP checks every quote, and doubtful companies go to you.
      </p>
      {show === "chart" && <p className="tb-key muted"><span>{keyText(unit)}</span><span><i className="tb-go" />Goes on to the next stage</span><span><i className="tb-stop" />Stops at this stage</span></p>}
      {!stages.list_stored && <p className="muted">Companies without a report were not stored with this run, so they are missing here.</p>}
    </Section>
  );
});

/** While the stages load the section keeps its height; if they cannot be read, it says so and the page goes on. */
export const StagesPlaceholder = ({ error }: { error: unknown }) => (
  <Section title="How the list came about"><div className="tb-stages-wait">{error ? <Failure of={error} /> : <Loading />}</div></Section>
);
