"""Builds `arp/db/reference/nace21_isic5.csv`: NACE Rev. 2.1 class -> ISIC Rev. 5 class, chained from three official tables
(Eurostat NACE 2.1 -> NACE 2, UN NACE 2 -> ISIC 4, UN ISIC 4 -> ISIC 5), because no official NACE 2.1 -> ISIC 5 table
is published yet. A class is mapped when the chain ends in exactly one ISIC 5 class (rule `unique`), or in several of
which one has the class's own digits (rule `same_code`); otherwise it is left out.

    python scripts/build_nace21_isic5.py <isic4_isic5_correspondence.xlsx>
(the UN file is in arp-demo-data, phase2-sources/03-isic5-cpc3; needs `openpyxl`)."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import openpyxl

REF = Path(__file__).resolve().parents[1] / "arp/research/standards_mapping/reference"
OUT = Path(__file__).resolve().parents[1] / "arp/db/reference/nace21_isic5.csv"


def build(isic4_isic5_xlsx: Path) -> list[tuple[str, str, str]]:
    nace21_nace2, nace2_isic4, isic4_isic5 = defaultdict(set), defaultdict(set), defaultdict(set)
    for r in csv.DictReader((REF / "eurostat_nace2_nace21.csv").open(encoding="utf-8-sig")):
        if r["LEVEL"] == "4":
            nace21_nace2[r["NACE_Rev_21_Code"]].add(r["NACE_Rev_2_Code"])
    for r in csv.DictReader((REF / "un_nace2_isic4.csv").open()):
        if len(r["NACE2code"]) == 5 and len(r["ISIC4code"]) == 4:
            nace2_isic4[r["NACE2code"]].add(r["ISIC4code"])
    for row in list(openpyxl.load_workbook(isic4_isic5_xlsx, read_only=True)["ISIC4-5"].iter_rows(values_only=True))[1:]:
        if row[1] and row[4]:
            isic4_isic5[str(row[1])].add(str(row[4]))
    rows = []
    for nace21, nace2s in sorted(nace21_nace2.items()):
        isic5 = {i5 for n2 in nace2s for i4 in nace2_isic4[n2] for i5 in isic4_isic5[i4]}
        if len(isic5) == 1:
            rows.append((nace21, isic5.pop(), "unique"))
        elif (same := nace21.replace(".", "")) in isic5:
            rows.append((nace21, same, "same_code"))
    return rows


if __name__ == "__main__":
    rows = build(Path(sys.argv[1]))
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["nace21", "isic5", "rule"])
        w.writerows(rows)
    print(f"{len(rows)} classes mapped -> {OUT}")
