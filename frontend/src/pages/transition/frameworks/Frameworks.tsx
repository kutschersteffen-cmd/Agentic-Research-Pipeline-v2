import "../../../styles/frameworks.css";
import { FrameworkBuilder } from "./FrameworkBuilder";
import { FrameworkList } from "./FrameworkList";

/** `#/transition/frameworks[/new | /<framework_id>]` (spec design-studio-redesign, slice 2). */
export function Frameworks({ params }: { params: string[] }) {
  const [id] = params;
  if (!id) return <FrameworkList />;
  return <FrameworkBuilder frameworkId={id === "new" ? null : id} />;
}
