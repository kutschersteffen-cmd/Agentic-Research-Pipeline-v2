import { useId, useState, type FormEvent } from "react";
import { Modal } from "../../../components/ui/Modal";
import { Failure, Field } from "../../../pages/theme-builder/parts";
import { decide, saveLimits, useFolderAction } from "./api";
import type { FolderView, WatchChoice, WatchItem } from "./contents";
import { folderHref } from "./words";

const CHOICES: [WatchChoice, string, string][] = [
  ["change", "Change the assumptions", "Step 4 opens as a new version. ARP then calculates, checks and writes the report again."],
  ["keep", "Keep the thesis", "It stays as it is. The next report is held against the same assumptions."],
  ["end", "End the watch", "The research stays. New reports are no longer looked for."],
];

export function DecideWindow({ folder, onClose }: { folder: FolderView; onClose: () => void }) {
  const form = useId();
  const [choice, setChoice] = useState<WatchChoice | null>(null);
  const [reason, setReason] = useState("");
  const [fault, setFault] = useState("");
  const send = useFolderAction(folder.folder_id, (picked: WatchChoice) => decide(folder, picked, reason.trim()), (now) => {
    onClose();
    if (now.next_step) window.location.hash = folderHref(folder.folder_id, now.next_step);
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!choice || !reason.trim()) return setFault(choice ? "Write a reason. It stays in the folder." : "Choose one of the three.");
    setFault("");
    send.mutate(choice);
  };
  return (
    <Modal title="What happens with the thesis?" compact onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={send.isPending} aria-busy={send.isPending}>Save decision</button>
      </>
    )}>
      <form id={form} className="tb-pane" onSubmit={submit} noValidate>
        <fieldset className="rs-choices">
          <legend className="visually-hidden">Decision</legend>
          {CHOICES.map(([id, name, what]) => (
            <label key={id}><input type="radio" name="choice" checked={choice === id} onChange={() => setChoice(id)} /><span>{name}<small className="rs-under">{what}</small></span></label>
          ))}
        </fieldset>
        <Field label="Reason"><textarea value={reason} rows={3} maxLength={1000} onChange={(e) => setReason(e.target.value)} /></Field>
        {fault && <p className="tb-failure" role="alert">{fault}</p>}
        <Failure of={send.error} />
      </form>
    </Modal>
  );
}

export function LimitsWindow({ folder, items, onClose }: { folder: FolderView; items: WatchItem[]; onClose: () => void }) {
  const form = useId();
  const limited = items.filter((i) => i.kind !== "judged");
  const several = new Set(items.map((i) => i.company)).size > 1;
  const [typed, setTyped] = useState(() => Object.fromEntries(limited.map((i) => [i.id, [String(i.low), String(i.high)]])));
  const [fault, setFault] = useState("");
  const send = useFolderAction(folder.folder_id, (limits: Record<string, [number, number]>) => saveLimits(folder.folder_id, limits), onClose);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const limits = Object.fromEntries(limited.map((i) => [i.id, typed[i.id].map((t) => (t.trim() ? Number(t) : NaN)) as [number, number]]));
    const wrong = limited.find((i) => !(limits[i.id][0] < limits[i.id][1]));
    if (wrong) return setFault(`${wrong.name}: the first number must be smaller than the second.`);
    setFault("");
    send.mutate(limits);
  };
  const change = (id: string, at: number, value: string) => setTyped((all) => ({ ...all, [id]: all[id].map((t, i) => (i === at ? value : t)) }));
  return (
    <Modal title="Limits" compact onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={send.isPending} aria-busy={send.isPending}>Save limits</button>
      </>
    )}>
      <form id={form} className="tb-pane" onSubmit={submit} noValidate>
        <p>Outside its limits a number speaks against the assumption. No report is read again.</p>
        <ul className="rs-lines rs-limits">
          {limited.map((i) => (
            <li key={i.id}>
              <div>{i.name}<small>{several && `${i.company}. `}Assumed: {i.assumed}. In %{i.kind === "net_debt" && " above or below it"}</small></div>
              {["from", "to"].map((end, at) => <input key={end} type="number" step="any" inputMode="decimal" aria-label={`${several ? `${i.company}, ` : ""}${i.name}, ${end}`} value={typed[i.id][at]} onChange={(e) => change(i.id, at, e.target.value)} />)}
            </li>
          ))}
        </ul>
        {fault && <p className="tb-failure" role="alert">{fault}</p>}
        <Failure of={send.error} />
      </form>
    </Modal>
  );
}
