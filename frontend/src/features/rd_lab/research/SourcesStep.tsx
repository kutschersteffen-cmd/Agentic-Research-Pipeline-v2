import { useId, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/ui/Modal";
import { useConfirm } from "../../../lib/useConfirm";
import { Failure, Field, ListWindow, count, usePick } from "../../../pages/theme-builder/parts";
import { saveStep, useFolderAction } from "./api";
import { contentOf, type Source } from "./contents";
import { DetailPanel } from "./DetailPanel";
import type { StepProps } from "./FolderPage";
import { StudyText } from "./StudyText";

export function SourcesStep({ folder, canEdit }: StepProps) {
  const sources = contentOf(folder, "sources")?.sources ?? [];
  const { picked, pick, close } = usePick<string>();
  const [adding, setAdding] = useState(false);
  const { ask, dialog } = useConfirm();
  const save = useFolderAction(folder.folder_id, (all: Source[]) => saveStep(folder, "sources", { sources: all }));
  const open = sources.find((s) => s.id === picked);
  const remove = (s: Source) => ask(
    { title: "Remove this study?", text: `“${s.title}” and its text leave the folder. The steps after the sources are written again.`, yes: "Remove", no: "Cancel" },
    () => { if (picked === s.id) close(); save.mutate(sources.filter((x) => x.id !== s.id)); },
  );
  return (
    <>
      <div className="tb-list-head">
        <span className="muted">{sources.length ? `${count(sources.length, "study", "studies")}. Remove what does not fit, or add a study you know.` : "No studies yet. The agent searches them, or you add your own."}</span>
        {canEdit && <button type="button" className="secondary" onClick={() => setAdding(true)}><Icon name="Add" />Add study</button>}
      </div>
      <Failure of={!adding && save.error} />
      {sources.length > 0 && (
        <ListWindow rows={sources} name={(s) => `${s.title} ${s.authors}`} find="Find a study">{(shown) => (
          <table className="tb-table" aria-label="Studies">
            <thead><tr><th>Study</th><th className="tb-w-type rs-wide">Read</th>{canEdit && <th className="tb-w-action"><span className="visually-hidden">Action</span></th>}</tr></thead>
            <tbody>
              {shown.map((s) => (
                <tr key={s.id} aria-selected={s.id === picked}>
                  <td>
                    <button type="button" className="tb-link" onClick={() => pick(s.id)}>{s.title}</button>
                    <small className="rs-under">{[s.authors, s.year].filter(Boolean).join(", ")}</small>
                    {s.why && <span className="rs-why">{s.why}</span>}
                  </td>
                  <td className="tb-nowrap rs-wide">{s.abstract_only ? "Abstract only" : "Full text"}</td>
                  {canEdit && <td><button type="button" className="secondary" disabled={sources.length === 1 || save.isPending} title={sources.length === 1 ? "The folder needs at least one study" : undefined} aria-label={`Remove ${s.title}`} onClick={() => remove(s)}>Remove</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}</ListWindow>
      )}
      {open && <DetailPanel title={`Study ${open.id}`} onClose={close}><StudyText source={open} /></DetailPanel>}
      {adding && <StudyWindow taken={sources.map((s) => s.id)} busy={save.isPending} error={save.error} onClose={() => { save.reset(); setAdding(false); }} onAdd={(s) => save.mutate([...sources, s], { onSuccess: () => setAdding(false) })} />}
      {dialog}
    </>
  );
}

function StudyWindow({ taken, busy, error, onAdd, onClose }: { taken: string[]; busy: boolean; error: unknown; onAdd: (source: Source) => void; onClose: () => void }) {
  const form = useId();
  const [typed, setTyped] = useState({ title: "", authors: "", year: "", url: "", text: "" });
  const [abstract, setAbstract] = useState(false);
  const set = (key: keyof typeof typed) => ({ value: typed[key], onChange: (e: { target: { value: string } }) => setTyped((all) => ({ ...all, [key]: e.target.value })) });
  const add = (e: FormEvent) => {
    e.preventDefault();
    let n = taken.length + 1;
    while (taken.includes(`s${n}`)) n++;
    onAdd({ id: `s${n}`, title: typed.title.trim(), authors: typed.authors.trim(), year: typed.year ? Number(typed.year) : null, url: typed.url.trim(), text: typed.text.trim(), abstract_only: abstract, why: "" });
  };
  return (
    <Modal title="Add study" onClose={onClose} foot={<><button type="button" className="secondary" onClick={onClose}>Cancel</button><button type="submit" form={form} disabled={busy} aria-busy={busy}>Add study</button></>}>
      <form id={form} className="tb-pane" onSubmit={add}>
        <Field label="Title"><input required maxLength={200} {...set("title")} /></Field>
        <div className="rs-figures">
          <Field label="Authors (optional)"><input maxLength={500} {...set("authors")} /></Field>
          <Field label="Year (optional)"><input type="number" min={1800} max={2100} {...set("year")} /></Field>
        </div>
        <Field label="Link"><input required type="url" pattern="https?://.+" placeholder="https://" {...set("url")} /></Field>
        <Field label="Text that the agent should read"><textarea required rows={6} maxLength={400_000} {...set("text")} /></Field>
        <label className="tb-check"><input type="checkbox" checked={abstract} onChange={(e) => setAbstract(e.target.checked)} />This is only the abstract</label>
        <Failure of={error} />
      </form>
    </Modal>
  );
}
