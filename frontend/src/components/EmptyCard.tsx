import type { ReactNode } from "react";

/** A page or list without content: what is missing, what it is for, and the next step (DESIGN.md, the Card Rule). */
export function EmptyCard({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
  return (
    <div className="empty-card" data-box="card">
      <strong>{title}</strong>
      {text && <p>{text}</p>}
      {children}
    </div>
  );
}
