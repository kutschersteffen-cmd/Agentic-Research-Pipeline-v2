import { RowsLoading } from "../../../../components/ui/RowsLoading";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { apiMessage } from "../../../../lib/apiError";
import { createBenchmark, listBenchmarks } from "./api";
import { benchmarkHref } from "./format";
import { Labeled } from "./Labeled";
import { Icon } from "../../../../components/Icon";
import { EmptyCard } from "../../../../components/EmptyCard";
import { LoadError } from "../../../../components/LoadError";

const WHAT = "A benchmark compares a data provider's values with what ARP extracts.";

/** `#/transition/benchmarks`: every benchmark, and a name field to start a new one. */
export function BenchmarkList({ canEdit }: { canEdit: boolean }) {
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["benchmarks"], queryFn: listBenchmarks });
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    try {
      const made = await createBenchmark(name.trim());
      void client.invalidateQueries({ queryKey: ["benchmarks"] });
      window.location.hash = benchmarkHref(made.benchmark_id, 1).slice(1);
    } catch (err) {
      setError(apiMessage(err));
    }
  }

  const rows = list.data?.benchmarks ?? [];
  return (
    <section className="card defs-bench-list" aria-label="Benchmarks">
      <div className="page-sub">
        {!(list.isSuccess && rows.length === 0 && !naming) && <p className="page-what">{WHAT}</p>}
        {canEdit && !naming && rows.length > 0 && <div className="scr-aside"><button type="button" onClick={() => setNaming(true)}><Icon name="Add" />New benchmark</button></div>}
      </div>
      {naming && (
        <form className="defs-bench-new" onSubmit={create}>
          <Labeled label="Name">
            {(id) => (
              <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required autoFocus />
            )}
          </Labeled>
          <button type="submit" disabled={!name.trim()}><Icon name="Add" />Create</button>
          <button type="button" className="secondary" onClick={() => { setNaming(false); setError(null); }}>Cancel</button>
        </form>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {list.isError && <LoadError what="The benchmarks" error={list.error} />}
      {list.isPending && <RowsLoading rows={6} what="Loading…" compact />}
      {list.isSuccess && rows.length === 0 && !naming && (
        <EmptyCard title="No benchmarks yet." text={WHAT}>
          {canEdit && <button type="button" onClick={() => setNaming(true)}><Icon name="Add" />New benchmark</button>}
        </EmptyCard>
      )}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone" aria-label="Benchmarks">
            <thead>
              <tr>{["Name", "Provider", "Companies", "Runs", "Updated"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.benchmark_id}>
                  <td data-label="Name"><a href={benchmarkHref(b.benchmark_id, 1)}>{b.name}</a></td>
                  <td data-label="Provider">{b.provider ?? ""}</td>
                  <td data-label="Companies">{b.companies}</td>
                  <td data-label="Runs">{b.runs}</td>
                  <td data-label="Updated">{b.updated_at.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
