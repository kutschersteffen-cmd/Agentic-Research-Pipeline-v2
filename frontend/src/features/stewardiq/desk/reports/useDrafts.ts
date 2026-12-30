import { useState } from "react";

/** What is typed and not saved, by section: it outlives a look at another section. */
export type Drafts = { texts: Record<string, string>; set: (key: string, text: string | null) => void };

export function useDrafts(): Drafts {
  const [texts, setTexts] = useState<Record<string, string>>({});
  const set = (key: string, text: string | null) => setTexts((before) => {
    const { [key]: _old, ...others } = before;
    return text === null ? others : { ...others, [key]: text };
  });
  return { texts, set };
}
