import { useState } from "react";

/** The texts of a form; `bind(name)` ties one of them to its field, `fill` sets several. */
export function useFields<T extends Record<string, string>>(start: T) {
  const [form, setForm] = useState(start);
  const bind = (name: keyof T) => ({ value: form[name], onChange: (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value }) });
  const fill = (texts: Partial<T>) => setForm({ ...form, ...texts });
  return { form, bind, fill };
}
