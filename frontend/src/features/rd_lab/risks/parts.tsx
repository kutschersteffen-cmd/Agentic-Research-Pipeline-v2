import { OriginalLink } from "../../../components/OriginalPage";
import { useState, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { LoadError } from "../../../components/LoadError";
import { EmptyCard } from "../../../components/EmptyCard";
import { ScreenHead } from "../../../components/ScreenHead";
import { Select } from "../../../components/ui/Select";
import { isNotFound } from "../../../lib/apiError";
import { Loading } from "../../../pages/theme-builder/parts";
import { useOverview } from "./api";
import { risksOf, type Risks } from "./model";

export const HOME = "#/risks";
export const riskHref = (key: string, tab = "companies") => `${HOME}/risk/${key}/${tab}`;
export const companyHref = (companyId: string, tab = "named") => `${HOME}/company/${companyId}/${tab}`;

/** Loads the collection for a screen; before the first one the screen says where it starts. */
export function WithRisks({ title, children }: { title: string; children: (risks: Risks) => ReactNode }) {
  const overview = useOverview();
  if (overview.data) return children(risksOf(overview.data));
  return (
    <div className="tb-page">
      <ScreenHead title={title} />
      {overview.isPending ? <Loading />
        : isNotFound(overview.error) ? <EmptyCard title="No risks collected yet" text="ARP reads the annual reports first and sorts what the companies say."><a className="button-link" href={HOME}>Open Collection</a></EmptyCard>
        : <LoadError what="The risks" error={overview.error} />}
    </div>
  );
}

/** One view of a few. */
export function Seg<T extends string | number>({ label, options, value, onChange }: { label: string; options: [T, string][]; value: T; onChange: (to: T) => void }) {
  return (
    <div className="cr-control">
      <span className="muted">{label}</span>
      <div className="seg" role="group" aria-label={label}>
        {options.map(([id, text]) => <button key={id} type="button" className={id === value ? "active" : undefined} aria-pressed={id === value} onClick={() => onChange(id)}>{text}</button>)}
      </div>
    </div>
  );
}

export const Pick = ({ label, options, value, onChange }: { label: string; options: [string, string][]; value: string; onChange: (to: string) => void }) => (
  <div className="cr-control"><span className="muted">{label}</span><Select name={label} value={value} onChange={onChange} options={options.map(([id, text]) => ({ value: id, label: text }))} /></div>
);

/** A wide drawing: it scrolls sideways when the screen is narrow. */
export const Drawing = ({ width, height, min, label, tall, children }: { width: number; height: number; min: number; label: string; tall?: boolean; children: ReactNode }) => (
  <div className="cr-drawing" data-tall={tall} tabIndex={0} role="region" aria-label={label}>
    <svg viewBox={`0 0 ${width} ${height}`} style={{ minWidth: min, maxWidth: width * 1.1 }} role="group" aria-label={label}>{children}</svg>
  </div>
);

export type Tipped = { "data-tip": string };
/** The lines of a mark's tooltip; the first one is the value. */
export const tip = (...lines: string[]): Tipped => ({ "data-tip": lines.join("|") });

/** Shows the tooltip of whatever mark below it is under the pointer or has the keyboard focus. */
export function Tips({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState<{ lines: string[]; x: number; y: number } | null>(null);
  const at = (target: EventTarget, x: number, y: number) => {
    const mark = (target as Element).closest<HTMLElement | SVGElement>("[data-tip]");
    setShown(mark ? { lines: mark.dataset.tip!.split("|"), x, y } : null);
  };
  return (
    <div className="cr-tips" onPointerMove={(e) => at(e.target, e.clientX, e.clientY)} onPointerLeave={() => setShown(null)} onClickCapture={() => setShown(null)}
      onFocus={(e) => { const box = e.target.getBoundingClientRect(); if (e.target.matches(":focus-visible")) at(e.target, box.left, box.bottom); }} onBlur={() => setShown(null)}>
      {children}
      {shown && createPortal(
        <div className="cr-tip" style={{ left: Math.min(shown.x + 14, window.innerWidth - 290), top: shown.y > window.innerHeight - 110 ? shown.y - 90 : shown.y + 18 }} aria-hidden="true">
          {shown.lines.map((line, i) => (i ? <span key={i}>{line}</span> : <b key={i}>{line}</b>))}
        </div>, document.body)}
    </div>
  );
}

/** What makes a mark of a drawing a button. */
export const button = (label: string, onPick: () => void, pressed?: boolean) => ({
  role: "button", tabIndex: 0, "aria-label": label, "aria-pressed": pressed, onClick: (e: MouseEvent) => { e.preventDefault(); onPick(); },
  onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(); } },
});

export const go = (href: string) => { window.location.hash = href; };

export const Bar = ({ share }: { share: number }) => <span className="cr-bar" aria-hidden="true"><i style={{ width: `${share * 100}%` }} /></span>;

/** The annual report behind a line, open at `quote`. */
export const Report = ({ url, quote, children = "Report" }: { url: string; quote?: string; children?: ReactNode }) => <OriginalLink title="Annual report" src={url} quote={quote}>{children}</OriginalLink>;

export type Tab<T extends string> = [T, string];

/** The pages of one risk or one company, as tabs below its title. */
export const Tabs = <T extends string>({ label, tabs, shown, href }: { label: string; tabs: Tab<T>[]; shown: T; href: (tab: T) => string }) => (
  <nav className="tabs cr-tabs" aria-label={label}>{tabs.map(([id, name]) => <a key={id} href={href(id)} className={id === shown ? "active" : undefined} aria-current={id === shown ? "page" : undefined}>{name}</a>)}</nav>
);
