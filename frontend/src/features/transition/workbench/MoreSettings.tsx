import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { COUNTRY_NAMES, countryCode, countryName } from "../../../lib/country";
import { isicName, SECTORS } from "../../../lib/isicNames";
import { toggledList } from "../../../lib/toggledList";
import type { FieldDefinition } from "../../../types";
import { docName, type FieldForm } from "./fieldForm";
import { derivableFrom, derivedBlocked, derivedIn, HIGH_RISK, isNumeric, isRouted, readsRest, REGIMES, settingsLine, WHEN_TEXTS, type Derived, type Limit, type Problem } from "./fieldSettings";
import { TagList } from "./TagList";
import { keepFocusInGroup } from "./useKeepFocus";

interface Part { form: FieldForm; set: (patch: Partial<FieldForm>) => void; problem: Problem | null }

/** The closed part of the field editor for what most fields leave as it is (spec schema-workbench-more-settings). It opens by itself when
 * one of its inputs has a `problem`, which then has the focus. `field` is null for a new one. */
export function MoreSettings({ field, fields, ...part }: Part & { field: FieldDefinition | null; fields: FieldDefinition[] }) {
  const { form, problem } = part;
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(problem);
  const content = useRef<HTMLDivElement>(null);
  if (problem !== seen) {
    setSeen(problem);
    if (problem) setOpen(true);
  }
  useEffect(() => { if (problem) content.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(); }, [problem]);

  const derived = !!derivedIn(form);
  const id = useId();
  return (
    <section className="swb-more">
      <h3>
        <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
          <span aria-hidden="true">{open ? "▾" : "▸"}</span><span>More settings</span><span className="swb-more-line">{settingsLine(form)}</span>
        </button>
      </h3>
      <div id={id} ref={content} hidden={!open}>
        {form.data_type === "boolean" && !form.computed && <AnswerFrom {...part} field={field} fields={fields} />}
        {!derived && !form.computed && <Reading {...part} />}
        <AppliesTo {...part} />
        {isNumeric(form) && (
          <Group title="Checks">
            <p className="muted">A value is sent to review when it differs by more than</p>
            <Percent {...part} input="priorChange">from last year’s value</Percent>
            <Percent {...part} input="crossSource">from another source</Percent>
          </Group>
        )}
        <Group title="Review">
          <Check on={form.highRisk} onChange={(highRisk) => part.set({ highRisk })}>{HIGH_RISK}</Check>
          <Percent {...part} input="acceptFrom">Accept without a person from a confidence of</Percent>
        </Group>
      </div>
    </section>
  );
}

const Group = ({ title, children }: { title: string; children: ReactNode }) => <fieldset className="swb-group"><legend>{title}</legend>{children}</fieldset>;

const Check = ({ on, disabled, onChange, children }: { on: boolean; disabled?: boolean; onChange: (on: boolean) => void; children: ReactNode }) =>
  <label className="swb-check"><input type="checkbox" checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /> <span>{children}</span></label>;

const Wrong = ({ problem, input }: { problem: Problem | null; input: Problem["input"] }) => (problem?.input === input ? <p className="error-text" role="alert">{problem.text}</p> : null);

function Percent({ form, set, problem, input, children }: Part & { input: Limit; children: ReactNode }) {
  return (
    <>
      <label className="swb-percent">
        <span>{children}</span>
        <input type="text" inputMode="decimal" value={form[input]} aria-invalid={problem?.input === input} onChange={(e) => set({ [input]: e.target.value })} />
        <span aria-hidden="true">%</span>
      </label>
      <Wrong problem={problem} input={input} />
    </>
  );
}

function AnswerFrom({ form, set, problem, field, fields }: Part & { field: FieldDefinition | null; fields: FieldDefinition[] }) {
  const name = useId();
  const { derived } = form;
  const [left, setLeft] = useState<Derived | null>(null); // what was chosen before `Read it in the documents`, for a way back
  const blocked = derived ? null : derivedBlocked(field, fields);
  const change = (patch: Partial<Derived>) => derived && set({ derived: { ...derived, ...patch } });
  const offered = derivableFrom(field, fields);
  const toggle = (id: string) => {
    const parts = toggledList(derived?.parts ?? [], id);
    change({ parts: offered.map((f) => f.field_id).filter((f) => parts.includes(f)) });
  };
  return (
    <Group title="Where the answer comes from">
      <label className="swb-check"><input type="radio" name={name} checked={!derived} onChange={() => { setLeft(derived); set({ derived: null }); }} /> <span>Read it in the documents</span></label>
      <label className="swb-check">
        <input type="radio" name={name} checked={!!derived} disabled={!!blocked} onChange={() => set({ derived: left ?? { when: "all", least: "2", parts: [] } })} />{" "}
        <span>Work it out from other yes or no fields, without the model</span>
      </label>
      {blocked && <p className="muted">{blocked}</p>}
      {derived?.when === "other" && <p className="muted">This field has a rule that this form cannot show. It is kept.</p>}
      {derived && derived.when !== "other" && (
        <div className="swb-made">
          <div className="swb-yes-when">
            <label><span>Yes when</span>
              <select value={derived.when} onChange={(e) => change({ when: e.target.value as Derived["when"] })}>
                {WHEN_TEXTS.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
              </select></label>
            {derived.when === "atLeast" && (
              <input type="text" inputMode="numeric" aria-label="How many" value={derived.least} aria-invalid={problem?.input === "least"} onChange={(e) => change({ least: e.target.value })} />
            )}
          </div>
          <Wrong problem={problem} input="least" />
          {offered.map((f, i) => (
            <label key={f.field_id} className="swb-check">
              <input type="checkbox" checked={derived.parts.includes(f.field_id)} aria-invalid={i === 0 && problem?.input === "parts"} onChange={() => toggle(f.field_id)} /> <span>{f.name}</span>
            </label>
          ))}
          <Wrong problem={problem} input="parts" />
        </div>
      )}
    </Group>
  );
}

function Reading({ form, set }: Part) {
  const types = form.doc_types;
  const move = (at: number, by: number) => {
    const next = [...types];
    [next[at], next[at + by]] = [next[at + by], next[at]];
    set({ doc_types: next, ordered: true });
  };
  return (
    <Group title="Reading">
      <div role="group" aria-label="Read the documents in this order" tabIndex={-1}>
        <span className="swb-label">Read the documents in this order</span>
        {!types.length && <p>Any order. Tick document types above to set one.</p>}
        <ol className="swb-order">
          {types.map((type, i) => (
            <li key={type}>
              <span className="muted">{i + 1}</span><span>{docName(type)}</span>
              {/* Not `disabled` at the ends: the button would lose the focus of the person who moves a type there. */}
              <button type="button" className="link-button" aria-label={`Move ${docName(type)} up`} aria-disabled={i === 0} onClick={() => i > 0 && move(i, -1)}>↑</button>
              <button type="button" className="link-button" aria-label={`Move ${docName(type)} down`} aria-disabled={i === types.length - 1} onClick={() => i < types.length - 1 && move(i, 1)}>↓</button>
            </li>
          ))}
        </ol>
        {types.length > 1 && (
          <p className="muted" role="status">
            {isRouted(form) ? "Only the first of these that a company has is read." : "All of these are read. Move one to set an order."}
          </p>
        )}
        {form.ordered && types.length > 1 && !form.sections.length && (
          <button type="button" className="link-button" onClick={(e) => { keepFocusInGroup(e.currentTarget); set({ ordered: false, fallback: true }); }}>Read all of these</button>
        )}
      </div>
      <Check on={readsRest(form)} disabled={!types.length && !form.sections.length} onChange={(fallback) => set({ fallback, ordered: true })}>
        Read other documents and sections when these are missing
      </Check>
      <TagList label="XBRL tags" entries={form.xbrl_tags} onChange={(xbrl_tags) => set({ xbrl_tags })}>
        <AddInput label="Add a tag" onAdd={(tag) => { if (tag) set({ xbrl_tags: [...new Set([...form.xbrl_tags, tag])] }); return true; }} />
      </TagList>
      <p className="muted">Tried first, in this order. A hit needs no model.</p>
    </Group>
  );
}

function AppliesTo({ form, set, problem }: Part) {
  const [entered, setEntered] = useState(false);
  const [picking, setPicking] = useState(false);
  const names = useId();
  const setSectors = (sectors: string[]) => set({ sectors, ...(!sectors.length && { unknownSector: true }) });
  // Leaving the input neither shows nor hides the message: that would move what was just clicked away from the pointer. The red border shows at once.
  const messageShown = !!form.unknownCountry && (entered || problem?.input === "country");
  const addCountry = (text: string, byEnter: boolean) => {
    const code = countryCode(text);
    const unknownCountry = code ? "" : text;
    setEntered(!!unknownCountry && (byEnter || messageShown));
    if (code) set({ countries: [...new Set([...form.countries, code])], unknownCountry });
    else if (unknownCountry !== form.unknownCountry) set({ unknownCountry });
    return !unknownCountry;
  };
  return (
    <Group title="Applies to">
      <TagList label="Sectors" none="All sectors" entries={form.sectors} nameOf={isicName} onChange={setSectors}>
        <button type="button" className="link-button" aria-expanded={picking} onClick={() => setPicking(!picking)}>{picking ? "Done" : "+ Choose"}</button>
      </TagList>
      {picking && <SectorList chosen={form.sectors} onChange={setSectors} />}
      {form.sectors.length > 0 && <Check on={form.unknownSector} onChange={(unknownSector) => set({ unknownSector })}>Also companies whose sector is not known</Check>}
      <TagList label="Countries" none="All countries" entries={form.countries} nameOf={(c) => countryName(c) ?? c} onChange={(countries) => set({ countries })}>
        <AddInput label="Add a country" list={names} wrong={!!form.unknownCountry} onAdd={addCountry} />
        <datalist id={names}>{COUNTRY_NAMES.map((name) => <option key={name} value={name} />)}</datalist>
      </TagList>
      {messageShown && <p className="error-text" role="alert">No country named “{form.unknownCountry}”.</p>}
      <div role="group" aria-label="Companies that report under">
        <span className="swb-label">Companies that report under</span>
        <div className="swb-regimes">
          {[...REGIMES, ...form.regimes.filter((r) => !REGIMES.includes(r))].map((r) => (
            <Check key={r} on={form.regimes.includes(r)} onChange={() => set({ regimes: toggledList(form.regimes, r) })}>{r}</Check>
          ))}
        </div>
      </div>
      <p className="muted">None ticked means all companies. Companies whose country or regime is not known are always asked.</p>
    </Group>
  );
}

/** An input that adds what is typed with Enter, or when it is left; `onAdd` gets the trimmed text, also an empty one, and says whether it could. */
function AddInput({ label, list, wrong, onAdd }: { label: string; list?: string; wrong?: boolean; onAdd: (text: string, byEnter: boolean) => boolean }) {
  const [text, setText] = useState("");
  const add = (byEnter: boolean) => { if (onAdd(text.trim(), byEnter)) setText(""); };
  return (
    <input
      type="text" aria-label={label} aria-invalid={wrong} placeholder={`${label}, press Enter`} list={list} value={text} onChange={(e) => setText(e.target.value)} onBlur={() => add(false)}
      onKeyDown={(e) => {
        if (e.key !== "Enter") return;
        e.preventDefault(); // Enter must not send the form
        add(true);
      }}
    />
  );
}

function SectorList({ chosen, onChange }: { chosen: string[]; onChange: (sectors: string[]) => void }) {
  const [text, setText] = useState("");
  const wanted = text.trim().toLowerCase();
  const found = SECTORS.filter(([code, name]) => code.startsWith(wanted) || name.toLowerCase().includes(wanted));
  return (
    <div>
      <input type="search" autoFocus aria-label="Find a sector" placeholder="Find a sector" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} />
      <div className="wb-scroll swb-sectors" role="group" aria-label="All sectors">
        {found.map(([code, name]) => <Check key={code} on={chosen.includes(code)} onChange={() => onChange(toggledList(chosen, code))}>{name}</Check>)}
        {!found.length && <p className="muted">No sector named “{text.trim()}”</p>}
      </div>
    </div>
  );
}
