"""How often the risk mapping puts a statement into the category that Claude gave it when it read the statement.

    cd backend && python scripts/risk_mapping_check.py

Needs a database with annual reports (ARP_POSTGRES_DSN) and the extra `arp[risks]`; no language model. The statements of
`read_by_hand.json` are split into five parts. Each part is held back once: the mapping learns without it and then sorts it. The label is one
reader's judgement, not a truth, and the words of the categories were written with the same statements in view, so new reports may do worse.
"""

from __future__ import annotations

from arp.config import get_settings
from arp.db.session import require_dsn
from arp.domains.rd_lab.company_risks import build
from arp.domains.rd_lab.company_risks.categories import CATEGORIES
from arp.domains.rd_lab.company_risks.mapping import KEYS, NOWHERE, Mapping, fingerprint, read_by_hand
from arp.domains.rd_lab.company_risks.run import _reports

PARTS = 5
AREA = {i: c.area for i, c in enumerate(CATEGORIES)}


def main() -> None:
    texts = build.read(_reports(require_dsn(get_settings()))).texts
    labels = read_by_hand()
    once = {fingerprint(t.heading): t for t in texts if fingerprint(t.heading) in labels}
    held = sorted(once)
    same_risk = same_area = 0
    for part in range(PARTS):
        out = held[part::PARTS]
        mapping = Mapping(texts, {k: v for k, v in labels.items() if k not in out})
        mapped = mapping.apply([once[k] for k in out])
        for i, key in enumerate(out):
            found = (mapped.categories_of(i) or [NOWHERE])[0]
            same_risk += found == labels[key]
            same_area += AREA.get(found) == AREA.get(labels[key])
    print(f"{len(held)} of {len(labels)} statements found, {len(KEYS)} categories")
    print(f"same category: {same_risk / len(held):.0%}, same area: {same_area / len(held):.0%}")


if __name__ == "__main__":
    main()
