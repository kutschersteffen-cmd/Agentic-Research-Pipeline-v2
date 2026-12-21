"""One table for the CI job summary: per journey and width, `walked` or the steps that failed (reads journeys.jsonl)."""

import json
import sys
from pathlib import Path

rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
print("| Journey | 1440 | 390 |\n|---|---|---|")
for name in dict.fromkeys(r["journey"] for r in rows):
    cell = {}
    for r in (r for r in rows if r["journey"] == name):
        bad = [f"{s['n']} {s['label']}" for s in r["steps"] if s["res"] == "FAIL"]
        cell[r["width"]] = "walked" if not bad else "failed at " + "; ".join(bad)
    print(f"| {name} | {cell.get(1440, '-')} | {cell.get(390, '-')} |")
