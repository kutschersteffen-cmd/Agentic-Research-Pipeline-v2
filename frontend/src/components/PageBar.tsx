import { Icon } from "./Icon";

/** A page above the open one: its name and where it is. */
export type Crumb = { label: string; href: string };

/** The page bar: the title of the screen, and for a page inside another one the links to the pages above it, the nearest last. */
export function PageBar({ title, above = [] }: { title: string; above?: Crumb[] }) {
  return (
    <div className="page-bar">
      {above.length > 0 && (
        <nav className="page-path" aria-label="Breadcrumb">
          {above.map((c) => <span key={c.href}><a href={c.href}>{c.label}</a><Icon name="Deeper" /></span>)}
        </nav>
      )}
      <h1>{title}</h1>
    </div>
  );
}
