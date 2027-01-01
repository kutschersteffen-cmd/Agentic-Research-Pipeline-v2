import { useQueryClient, useMutation } from "@tanstack/react-query";
import { dateText } from "../../../lib/runs";
import { needsHoldings, readAgain, reason, undoChange, type Change } from "./queries";
import { Icon } from "../../../components/Icon";
import { afterwards } from "../../../lib/storing";

const WHOLE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
export const euros = (value: number | null) => (value === null ? "–" : `EUR ${WHOLE.format(value)}`);
export const count = (n: number) => WHOLE.format(n);
export const total = (held: { value_eur: number | null }[]) => (held.every((h) => h.value_eur === null) ? null : held.reduce((sum, h) => sum + (h.value_eur ?? 0), 0));
export const plural = (n: number, one: string, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;

export const Failure = ({ error }: { error: Error | null }) => error && <p className="error-text" role="alert">{reason(error)}</p>;

/** What a list shows instead of its rows while it has none. */
export function NotRead({ query, what }: { query: { isPending: boolean; error: Error | null; refetch: () => unknown }; what: string }) {
  if (needsHoldings(query.error)) return <p className="muted">Needs holdings access.</p>;
  if (query.isPending) return <p className="muted loading" role="status">{`Loading ${what}…`}</p>;
  return (
    <div role="alert">
      <p className="error-text">{`ARP could not read ${what}. Nothing was changed.`}</p>
      <button type="button" onClick={() => void query.refetch()}><Icon name="Refresh" />Try again</button>
    </div>
  );
}

/** Takes changes back, the newest first. */
export function useUndo(onUndone?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (ids: string[]) => { for (const id of [...ids].reverse()) await undoChange(id); },
    onSuccess: onUndone,
    onSettled: (_, error) => afterwards(error, readAgain(queryClient)),
  });
}

/** Recorded changes with their undo. */
export function ChangeTable({ changes }: { changes: Change[] }) {
  const undo = useUndo();
  return (
    <>
      <Failure error={undo.error} />
      <div className="table-wrap pf-scroll">
        <table className="data-table pf-table pf-figures sm-changes">
          <thead><tr><th>What</th><th>Undo</th><th>By</th><th>Date</th></tr></thead>
          <tbody>
            {changes.map((c) => (
              <tr key={c.change_id}>
                <td>{c.kind === "release" ? <a href="#/release">{c.title}</a> : c.title}{c.detail && <small>{c.detail}</small>}</td>
                <td>
                  {c.undone_at
                    ? <span className="muted">{`Undone by ${c.undone_by_name}`}</span>
                    : c.can_undo && <button type="button" className="link-button" aria-label={`Undo: ${c.title}`} disabled={undo.isPending} aria-busy={undo.isPending && undo.variables[0] === c.change_id} onClick={() => undo.mutate([c.change_id])}>Undo</button>}
                </td>
                <td>{c.by_name}</td>
                <td>{dateText(c.at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
