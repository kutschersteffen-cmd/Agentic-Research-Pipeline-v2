import { useState } from "react";

/** A boolean the browser remembers (a collapsed panel); without storage it is the default and still works. */
export function usePref(key: string, initial: boolean): [boolean, (v: boolean) => void] {
  const [value, setValue] = useState(() => {
    try {
      const v = localStorage.getItem(key);
      return v === null ? initial : v === "1";
    } catch {
      return initial;
    }
  });
  return [value, (v) => {
    setValue(v);
    try {
      localStorage.setItem(key, v ? "1" : "0");
    } catch {
      // storage blocked: the choice lasts until the page is left
    }
  }];
}
