import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { saveBlob } from "../../api/client";
import { Icon } from "../../components/Icon";
import { Failure, Field, Note, count } from "../theme-builder/parts";
import { exportRatings, refOf, type ThemeState } from "../theme-builder/themeApi";

/** The approved list as a CSV file, for clients or for internal use. */
export function ExportList({ theme }: { theme: ThemeState }) {
  const [audience, setAudience] = useState<"public" | "internal">("public");
  const save = useMutation({
    mutationFn: () => exportRatings(refOf(theme), audience),
    onSuccess: (file) => saveBlob(new Blob([file.csv], { type: "text/csv;charset=utf-8" }), `${theme.name.replace(/[^\p{L}\p{N}]+/gu, "-").toLowerCase()}-v${theme.version}-${audience}.csv`),
  });
  return (
    <>
      <div className="tb-fields">
        <Field label="Export for"><select value={audience} onChange={(e) => { setAudience(e.target.value as "public" | "internal"); save.reset(); }}><option value="public">Public</option><option value="internal">Internal</option></select></Field>
        <button type="button" className="secondary" disabled={save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}><Icon name="Download" />Export CSV</button>
      </div>
      <Failure of={save.error} />
      {save.data
        ? <Note tone="good">Exported: {count(save.data.rows.length, "company", "companies")}, {count(save.data.redacted_count, "rating", "ratings")} left out. The file is in your downloads.</Note>
        : <p className="muted">Ratings that rest on non-public information are left out of the public export.</p>}
    </>
  );
}
