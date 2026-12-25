import type { ReactNode } from "react";
import { Icon } from "./Icon";

/** A page or list without content: what is missing, what it is for, and the next step (DESIGN.md, the Card Rule). */
export function EmptyCard({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
  return (
    <div className="empty-card" data-box="card">
      <span><Icon name="Document" /></span>
      <strong>{title}</strong>
      {text && <p>{text}</p>}
      {children}
    </div>
  );
}
