// The addresses of the Schema Workbench and the Benchmarks page. A path is for `navigate`, an href for a link.

export const WORKBENCH = "/transition/workbench";
export const schemaPath = (schemaId: string) => `${WORKBENCH}/${encodeURIComponent(schemaId)}`;
export const schemaHref = (schemaId: string) => `#${schemaPath(schemaId)}`;
/** `New schema`; `query` says what to start from: `theme`, `draft`, `return`. */
export const newSchemaHref = (query: Record<string, string> = {}) => {
  const q = new URLSearchParams(query).toString();
  return `#${WORKBENCH}/new${q && `?${q}`}`;
};
