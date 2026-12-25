// Stops the build when the main script has grown too far (spec shadcn-look, decision 18). `bundle-size.json` holds its size, compressed, on main
// before Base UI came in, and the 170 KB it may grow by.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const dist = process.argv[2] ?? "dist";
const { mainScriptGzip, mayGrowBy } = JSON.parse(readFileSync(new URL("bundle-size.json", import.meta.url), "utf8"));
const file = /<script type="module"[^>]* src="[^"]*?(assets\/[^"]+)"/.exec(readFileSync(join(dist, "index.html"), "utf8"))[1];
const size = gzipSync(readFileSync(join(dist, file))).length;
const kb = (bytes) => `${Math.round(bytes / 1024)} KB`;
console.log(`Main script: ${kb(size)} compressed, at most ${kb(mainScriptGzip + mayGrowBy)}.`);
if (size > mainScriptGzip + mayGrowBy) {
  console.error("The main script is too large. Load the new part with the page that uses it (React.lazy).");
  process.exit(1);
}
