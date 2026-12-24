import { useState } from "react";
import { Icon } from "../../../../components/Icon";
import { deskApi } from "../deskApi";
import { errorDetail } from "../votes";

/** `Copy CSV` and `Download CSV`: the recommendations of every researched meeting, as the server writes them. */
export function CsvButtons({ only }: { only?: "copy" }) {
  const [state, setState] = useState<"idle" | "busy" | "copied" | "failed">("idle");
  const [error, setError] = useState("");
  const run = async (act: (csv: string) => void | Promise<void>, done: "copied" | "idle") => {
    setState("busy");
    try {
      await act(await deskApi.csv());
      setState(done);
      if (done === "copied") setTimeout(() => setState("idle"), 1800);
    } catch (e) {
      setError(errorDetail(e));
      setState("failed");
    }
  };
  const copy = () => run((csv) => navigator.clipboard.writeText(csv.replace(/^\uFEFF/, "")), "copied");
  const download = () => run((csv) => {
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "recommendations.csv";
    a.click();
    URL.revokeObjectURL(url);
  }, "idle");
  return (
    <div className="dk-csv">
      <button type="button" className="secondary" disabled={state === "busy"} onClick={() => void copy()}><Icon name="Copy" />{state === "copied" ? "Copied" : "Copy CSV"}</button>
      {only !== "copy" && <button type="button" className="secondary" disabled={state === "busy"} onClick={() => void download()}><Icon name="Download" />Download CSV</button>}
      {state === "failed" && <span className="error-text" role="alert">{error}</span>}
    </div>
  );
}
