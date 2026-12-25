import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Modal } from "../../../../components/ui/Modal";
import { policiesApi, type VotingPolicy } from "../policies";
import { errorDetail } from "../votes";
import { engineApi } from "./api";
import { Labelled } from "./ui";

// New policy, copy of a policy and rename: a name, a description and, for a new one, the policy it starts from (or no rules at all).

type Props = { policies: VotingPolicy[]; mode: "new" | "copy" | "rename"; from: VotingPolicy; onClose: () => void; onDone: (name: string) => void };
const EMPTY = "empty";

/** `Name (copy)`, `Name (copy 2)`: the first that no policy has. */
function copyName(policies: VotingPolicy[], name: string): string {
  const taken = new Set(policies.map((p) => p.name.toLowerCase()));
  let copy = `${name} (copy)`;
  for (let n = 2; taken.has(copy.toLowerCase()); n++) copy = `${name} (copy ${n})`;
  return copy;
}

export function PolicyDialog({ policies, mode, from, onClose, onDone }: Props) {
  const [name, setName] = useState(mode === "rename" ? from.name : mode === "copy" ? copyName(policies, from.name) : "");
  const [description, setDescription] = useState(mode === "new" ? "" : from.description ?? "");
  const form = useId();
  const [start, setStart] = useState(String(from.version));
  const taken = policies.some((p) => p.version !== (mode === "rename" ? from.version : -1) && p.name.toLowerCase() === name.trim().toLowerCase());
  const save = useMutation({
    mutationFn: async () => {
      const text = description.trim();
      if (mode === "rename") return void (await engineApi.rename(from.version, name.trim(), text));
      const empty = start === EMPTY;
      await policiesApi.save({ name: name.trim(), from_version: empty ? policies[0].version : Number(start), limits: {}, description: text || null, ...(empty ? { empty: true } : {}) });
    },
    onSuccess: () => onDone(name.trim()),
  });
  return (
    <Modal title={mode === "rename" ? "Rename policy" : mode === "copy" ? "Copy policy" : "New policy"} onClose={onClose} compact foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={!name.trim() || taken || save.isPending} aria-busy={save.isPending}>{mode === "rename" ? "Rename" : "Create policy"}</button>
      </>
    )}>
      <form id={form} className="pe-dialog" onSubmit={(e) => { e.preventDefault(); if (name.trim() && !taken) save.mutate(); }}>
        <Labelled label="Name" wide><input type="text" autoFocus aria-label="Policy name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Labelled>
        {taken && <p className="error-text" role="alert">Another policy already has this name.</p>}
        <Labelled label="Description" wide><textarea aria-label="Policy description" rows={2} maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} /></Labelled>
        {mode === "new" && (
          <Labelled label="Start from" wide>
            <select aria-label="Start from" value={start} onChange={(e) => setStart(e.target.value)}>
              {policies.map((p) => <option key={p.version} value={p.version}>{p.name}</option>)}
              <option value={EMPTY}>Empty policy</option>
            </select>
          </Labelled>
        )}
        {save.error && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      </form>
    </Modal>
  );
}
