import { FILE_FORMATS, type FileFormat } from "./files";
import { MenuItem } from "./Menu";

/** The formats of a file as the items of a menu. `save`: null while a file is being made. */
export function FileItems({ save, close }: { save: ((format: FileFormat) => void) | null; close: () => void }) {
  return (Object.keys(FILE_FORMATS) as FileFormat[]).map((format) => <MenuItem key={format} disabled={!save} onClick={() => { close(); save?.(format); }}>{FILE_FORMATS[format]}</MenuItem>);
}
