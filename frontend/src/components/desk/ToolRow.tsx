import type { ReactNode } from "react";

/** The row between the ask box and the content: what is going on, then what can be done with it. `tone` "act" is amber (a
 * person must do something), "work" blue (ARP works). */
export function ToolRow({ text, tone, children }: { text?: string; tone?: "act" | "work"; children?: ReactNode }) {
  return (
    <div className="desk-tool">
      <p role="status" data-tone={tone} title={text}>{text}</p>
      {children}
    </div>
  );
}
