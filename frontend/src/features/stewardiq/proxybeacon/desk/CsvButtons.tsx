import { useState } from "react";
import { CopyButton } from "../../../../components/CopyButton";
import { Icon } from "../../../../components/Icon";
import { deskApi } from "../deskApi";
import { errorDetail, saveText } from "../votes";

/** `Copy CSV` and `Download CSV`: the recommendations of every researched meeting, as the server writes them. */
export function CsvButtons({ only }: { only?: "copy" }) {
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  const [error, setError] = useState("");
  const run = async (act: (csv: string) => void | Promise<void>) => {
    setState("busy");
    try {
      await act(await deskApi.csv());
      setState("idle");
    } catch (e) {
      setError(errorDetail(e));
      setState("failed");
      throw e;
    }
  };
  const copy = () => run((csv) => navigator.clipboard.writeText(csv.replace(/^\uFEFF/, "")));
  const download = () => run((csv) => saveText(csv, "text/csv;charset=utf-8", "recommendations.csv")).catch(() => undefined);
  return (
    <div className="dk-csv">
      <CopyButton className="secondary" disabled={state === "busy"} copy={copy}>Copy CSV</CopyButton>
      {only !== "copy" && <button type="button" className="secondary" disabled={state === "busy"} aria-busy={state === "busy"} onClick={() => void download()}><Icon name="Download" />Download CSV</button>}
      {state === "failed" && <span className="error-text" role="alert">{error}</span>}
    </div>
  );
}
