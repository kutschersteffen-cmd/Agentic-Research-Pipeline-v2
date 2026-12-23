import "../definitions.css";
import { useLocation } from "react-router-dom";
import { ScreenHead } from "../../../../components/ScreenHead";
import { useMe } from "../../../../lib/reviewer";
import { BenchmarkList } from "./BenchmarkList";
import { BenchmarkPage } from "./BenchmarkPage";

/** `#/transition/benchmarks[/<benchmark id>/<step>]`: a data provider's values against what ARP extracts. */
export function Benchmarks({ params: [id, step] }: { params: string[] }) {
  const { search } = useLocation();
  const me = useMe();
  const canEdit = !!me && me.role !== "viewer";
  return (
    <div className="page scr-page scr-flat ds-page defs-page">
      <ScreenHead title="Benchmarks" />
      {id ? <BenchmarkPage key={id} id={id} step={step} search={search} canEdit={canEdit} /> : <BenchmarkList canEdit={canEdit} />}
    </div>
  );
}
