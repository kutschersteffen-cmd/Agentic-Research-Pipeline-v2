import { FILE_FORMATS, type FileFormat } from "./files";
import { MenuItem } from "../../../components/ui/Menu";

/** The formats of a file as the items of a menu. `save`: null while a file is being made. */
export function FileItems({ save }: { save: ((format: FileFormat) => void) | null }) {
  return (Object.keys(FILE_FORMATS) as FileFormat[]).map((format) => <MenuItem key={format} disabled={!save} onClick={() => save?.(format)}>{FILE_FORMATS[format]}</MenuItem>);
}
