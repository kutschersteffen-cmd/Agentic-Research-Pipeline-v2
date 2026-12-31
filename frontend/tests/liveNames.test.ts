import test from "node:test";
import assert from "node:assert/strict";
import { shortName, splitAtNames, valuesIn } from "../src/lib/liveNames.ts";
import { paletteItems, taskItem } from "../src/lib/commandPalette.ts";

test("a company is found by its full name or without its legal form, as a whole word, once", () => {
  assert.equal(shortName("RWE AG"), "RWE");
  assert.equal(shortName("Acme Holdings plc"), "Acme Holdings");
  assert.equal(shortName("3M"), "3M");
  assert.deepEqual(splitAtNames("RWE leads. RWE AG again, not RWEX.", ["RWE AG"], valuesIn(["RWE"])), [{ text: "RWE", name: "RWE AG" }, { text: " leads. RWE AG again, not RWEX." }]);
  assert.deepEqual(splitAtNames("Ask Siemens Energy, not Siemens.", ["Siemens AG", "Siemens Energy AG"], valuesIn(["Siemens AG", "Siemens Energy AG"])).filter((p) => p.name).map((p) => [p.text, p.name]), [["Siemens Energy", "Siemens Energy AG"], ["Siemens", "Siemens AG"]]);
  const RWE = splitAtNames("RWE AG leads.", ["RWE AG"]); // the full name needs no data
  assert.deepEqual(RWE.map((p) => p.name), ["RWE AG", undefined]);
  assert.equal(splitAtNames("SAP AG leads.", ["SAP SE"], valuesIn({ rows: [{ company: "SAP SE" }] }))[0].name, "SAP SE"); // another legal form
  assert.deepEqual(splitAtNames("Nothing here", []), [{ text: "Nothing here" }]);
});

test("our engagement never stands at another company or at an ordinary word", () => {
  const none = (text: string, names: string[], said: unknown) => assert.deepEqual(splitAtNames(text, names, valuesIn(said)), [{ text }]);
  none("Siemens Energy emits more than Siemens Healthineers.", ["Siemens AG"], ["Siemens AG", "Siemens Energy AG"]);
  none("BASF Coatings, Shell Midstream Partners and Fresenius Medical Care AG", ["BASF SE", "Shell plc", "Fresenius SE & Co. KGaA"], ["BASF SE", "Shell plc", "Fresenius SE & Co. KGaA"]);
  none("Target year 2045 is missing. Next steps: Orange bars. Block the vote. The Gap is wide.", ["Target Corporation", "Next plc", "Orange SA", "Block, Inc.", "Gap Inc."], { rows: [{ company: "RWE AG", weight: 3 }], note: null });
});

test("the search finds the tasks that wait, before the runs", () => {
  const task = taskItem({ id: "T/1", title: "Heat pumps", about: "Alpha, Beta" });
  assert.deepEqual(task, { label: "Heat pumps", hint: "Inbox\u2003Alpha, Beta", href: "#/inbox?task=T%2F1" });
  assert.deepEqual(paletteItems([], [{ label: "run", href: "#/r" }], [task]).slice(-2).map((i) => i.label), ["Heat pumps", "run"]);
});
