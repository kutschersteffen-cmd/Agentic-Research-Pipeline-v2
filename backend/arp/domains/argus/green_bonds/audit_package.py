"""Everything a person outside ARP needs to check a saved result: the result as Excel, its inputs, and the reports it comes from."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile

from arp.domains.argus.green_bonds.model import CalculationInput
from arp.domains.argus.green_bonds.reading import CheckedCalculation
from arp.domains.argus.green_bonds.workbook import documents, workbook

README = """Green bond impact: {portfolio}, holdings of {day}

Avoided CO2: {avoided:,.1f} t a year, {per_million:,.2f} t for each EUR 1 million of the portfolio.
Saved {saved_at} by {saved_by}. {released} {again}

result.xlsx     The result with formulas. Each total leads back to the reported figure, its page and the exchange rate.
sources.csv     The reports the figures come from, with address and pages. The reports themselves are not in this package.
inputs.json     Holdings, reported figures, exchange rates and rules as they were saved.
result.json     The result as it was saved.
checksums.txt   SHA-256 of each file. To check them: sha256sum -c checksums.txt
"""


def audit_package(saved: CheckedCalculation, inputs: dict) -> bytes:
    data = CalculationInput.model_validate(inputs)
    again = "Calculated again from the saved inputs it gives the same result." if saved.same_again else "Calculated again from the saved inputs it gives another result now: ARP calculates differently since."
    files = {
        "README.txt": README.format(
            portfolio=data.portfolio, day=data.as_of_date, avoided=saved.avoided, per_million=saved.per_million, saved_at=f"{saved.saved_at:%Y-%m-%d %H:%M} UTC",
            saved_by=saved.saved_by, again=again,
            released=f"Released {saved.released_at:%Y-%m-%d} by {saved.released_by}." if saved.released_at else "Not released.").encode(),
        "result.xlsx": workbook(data, saved.result),
        "sources.csv": _sources(data),
        "inputs.json": json.dumps(inputs, indent=1, ensure_ascii=False).encode(),
        "result.json": saved.result.model_dump_json(indent=1).encode(),
    }
    files["checksums.txt"] = "".join(f"{hashlib.sha256(content).hexdigest()}  {name}\n" for name, content in files.items()).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return out.getvalue()


def _sources(data: CalculationInput) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows([("document", "address", "pages"), *documents(data)])
    return out.getvalue().encode("utf-8-sig")
