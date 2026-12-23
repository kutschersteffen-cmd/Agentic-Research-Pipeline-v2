import { useEffect, useState } from "react";

/** `undo` belongs to the layout `of`; another one that was opened since is not changed. */
type Said = { text: string; undo?: () => void; of?: string; /** Stays until the next message. */ lasting?: boolean };

const SHOWN_MS = 6000;
/** The short message at the bottom of a page. */
export function useToast() {
  const [said, setSaid] = useState<Said | null>(null);
  useEffect(() => {
    if (!said || said.lasting) return;
    const timer = setTimeout(() => setSaid(null), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [said]);
  return [said, setSaid] as const;
}
