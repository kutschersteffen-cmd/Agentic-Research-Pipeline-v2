"""Real SEC DEF 14A HTML Lab — deterministic HTML & fee-table parser at $0 LLM cost."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from stewardos.core.types import ResolutionCategory
from stewardos.domains.proxy_beacon.policy_engine import PolicyInput, evaluate_house_policy

SAMPLE_SEC_HTML_FILINGS: dict[str, dict[str, str | int]] = {
    "NVIDIA (2026)": {
        "ticker": "NVDA",
        "issuer_name": "NVIDIA Corporation",
        "meeting_year": 2026,
        "html": (
            "<html><body>\n"
            "<h1>NVIDIA CORPORATION — 2026 NOTICE OF ANNUAL MEETING OF STOCKHOLDERS</h1>\n"
            "<p>Proposal 1: Election of Directors. Our Board consists of 13 nominees, 12 of whom "
            "(92.3%) are independent. Average director attendance was 98%.</p>\n"
            "<p>Proposal 2: Advisory Approval of Executive Compensation (Say-on-Pay). At our 2025 "
            "annual meeting, approximately 91.8% of votes cast approved our Say-on-Pay proposal. "
            "CEO total pay was 1.9x peer group median.</p>\n"
            "<p>Proposal 3: Ratification of PricewaterhouseCoopers LLP as Independent Registered "
            "Public Accounting Firm. PricewaterhouseCoopers LLP has served as our independent "
            "auditor since 2004 (22 years).</p>\n"
            "<table>\n"
            "<tr><th>Fee Category ($ in thousands)</th><th>FY 2026</th></tr>\n"
            "<tr><td>Audit Fees</td><td>$8,420</td></tr>\n"
            "<tr><td>Audit-Related Fees</td><td>$310</td></tr>\n"
            "<tr><td>Tax Fees</td><td>$640</td></tr>\n"
            "<tr><td>All Other Fees</td><td>$45</td></tr>\n"
            "<tr><td>Total Fees</td><td>$9,415</td></tr>\n"
            "</table>\n</body></html>"
        ),
    },
    "Walmart (2026)": {
        "ticker": "WMT",
        "issuer_name": "Walmart Inc.",
        "meeting_year": 2026,
        "html": (
            "<html><body>\n"
            "<h1>WALMART INC. — 2026 DEFINITIVE PROXY STATEMENT (DEF 14A)</h1>\n"
            "<p>Proposal 1: Election of Directors. Our Board consists of 11 nominees, 8 of whom "
            "(72.7%) are independent. Average director attendance was 96%.</p>\n"
            "<p>Proposal 2: Advisory Vote to Approve Executive Compensation (Say-on-Pay). At our "
            "2025 annual meeting, 94.0% of votes cast approved our Say-on-Pay proposal. "
            "CEO pay equaled 2.2x peer group median.</p>\n"
            "<p>Proposal 3: Ratification of Ernst &amp; Young LLP as Independent Accountants. "
            "Ernst &amp; Young LLP has served as our independent auditor for 56 years.</p>\n"
            "<table>\n"
            "<tr><th>Fee Category ($ in thousands)</th><th>FY 2026</th></tr>\n"
            "<tr><td>Audit Fees</td><td>$24,800</td></tr>\n"
            "<tr><td>Audit-Related Fees</td><td>$1,450</td></tr>\n"
            "<tr><td>Tax Fees</td><td>$1,820</td></tr>\n"
            "<tr><td>All Other Fees</td><td>$110</td></tr>\n"
            "<tr><td>Total Fees</td><td>$28,180</td></tr>\n"
            "</table>\n</body></html>"
        ),
    },
    "Apple (2026)": {
        "ticker": "AAPL",
        "issuer_name": "Apple Inc.",
        "meeting_year": 2026,
        "html": (
            "<html><body>\n"
            "<h1>APPLE INC. — 2026 PROXY STATEMENT (DEF 14A)</h1>\n"
            "<p>Proposal 1: Election of Directors. Our Board consists of 8 nominees, 7 of whom "
            "(87.5%) are independent. Average director attendance was 99%.</p>\n"
            "<p>Proposal 2: Advisory Vote to Approve Executive Compensation (Say-on-Pay). At our "
            "2025 annual meeting, 92.6% of votes cast approved our Say-on-Pay proposal. "
            "CEO compensation was 2.1x peer group median.</p>\n"
            "<p>Proposal 3: Ratification of Ernst &amp; Young LLP. Auditor tenure is 16 years.</p>\n"
            "<table>\n"
            "<tr><th>Fee Category ($ in thousands)</th><th>FY 2026</th></tr>\n"
            "<tr><td>Audit Fees</td><td>$18,900</td></tr>\n"
            "<tr><td>Audit-Related Fees</td><td>$920</td></tr>\n"
            "<tr><td>Tax Fees</td><td>$1,100</td></tr>\n"
            "<tr><td>All Other Fees</td><td>$80</td></tr>\n"
            "<tr><td>Total Fees</td><td>$21,000</td></tr>\n"
            "</table>\n</body></html>"
        ),
    },
}


class _SimpleHTMLStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.rows: list[list[str]] = []
        self._in_tr = False
        self._in_cell = False
        self._curr_row: list[str] = []
        self._curr_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._in_tr = True
            self._curr_row = []
        elif tag in {"td", "th"} and self._in_tr:
            self._in_cell = True
            self._curr_cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._in_cell:
            self._in_cell = False
            self._curr_row.append(" ".join("".join(self._curr_cell).split()))
        elif tag == "tr" and self._in_tr:
            self._in_tr = False
            if self._curr_row:
                self.rows.append(self._curr_row)
        elif tag in {"p", "h1", "h2", "h3", "div", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)
        if self._in_cell:
            self._curr_cell.append(data)


def _parse_money(val: str) -> float | None:
    m = re.search(r"\$?\s*([\d,]+(?:\.\d+)?)", val)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def analyze_sec_def14a_html(raw_html: str, meeting_year: int = 2026) -> dict:
    """Deterministically parse SEC DEF 14A HTML (text + auditor fee tables) at $0 LLM cost."""
    stripper = _SimpleHTMLStripper()
    stripper.feed(raw_html)
    plain_text = " ".join("".join(stripper.parts).split())

    facts: dict[str, float] = {}
    evidence: list[dict] = []

    # 1. Auditor fee table extraction
    fee_map = {
        "audit fees": "audit_fees",
        "audit-related fees": "audit_related_fees",
        "tax fees": "tax_fees",
        "all other fees": "all_other_fees",
        "total fees": "total_auditor_fees",
    }
    for row in stripper.rows:
        if len(row) < 2:
            continue
        key_low = row[0].strip().lower()
        for label, code in fee_map.items():
            if key_low == label or key_low.startswith(label):
                amt = _parse_money(row[1])
                if amt is not None:
                    facts[code] = amt
                    evidence.append({
                        "fact_code": code,
                        "value": amt,
                        "source": "HTML Fee Table",
                        "quote": f"{row[0]}: {row[1]}",
                    })

    if "audit_fees" in facts and "total_auditor_fees" in facts and facts["total_auditor_fees"] > 0:
        non_audit = facts["total_auditor_fees"] - facts["audit_fees"]
        non_audit_pct = round((non_audit / facts["total_auditor_fees"]) * 100.0, 2)
        facts["non_audit_fee_pct"] = non_audit_pct
        evidence.append({
            "fact_code": "non_audit_fee_pct",
            "value": non_audit_pct,
            "source": "Deterministic Sum Check",
            "quote": (
                f"Non-audit fees (${non_audit:,.0f}k) / Total fees "
                f"(${facts['total_auditor_fees']:,.0f}k) = {non_audit_pct}%"
            ),
        })

    # 2. Text governance extractors
    regex_specs = [
        ("board_independence_pct", r"\((\d{1,3}(?:\.\d+)?)\s*%\)\s*(?:are\s+)?independent", "Board Independence"),
        ("board_attendance_pct", r"attendance\s+(?:was\s+)?(\d{1,3}(?:\.\d+)?)\s*%", "Board Attendance"),
        ("prior_say_on_pay_support_pct", r"(\d{1,3}(?:\.\d+)?)\s*%\s+of\s+votes\s+cast\s+approved\s+our\s+say[- ]on[- ]pay", "Prior Say-on-Pay"),
        ("ceo_pay_vs_peer_ratio", r"(\d+(?:\.\d+)?)\s*x\s+peer(?:\s+group)?\s+median", "CEO Pay Multiple"),
        ("auditor_tenure_years", r"(?:\((\d{1,3})\s+years?\)|for\s+(\d{1,3})\s+years?|tenure\s+is\s+(\d{1,3})\s+years?)", "Auditor Tenure"),
    ]
    for code, pat, label in regex_specs:
        m = re.search(pat, plain_text, re.IGNORECASE)
        if m:
            raw_v = next((g for g in m.groups() if g is not None), None)
            if raw_v is not None:
                facts[code] = float(raw_v)
                start = max(0, m.start() - 40)
                end = min(len(plain_text), m.end() + 50)
                evidence.append({
                    "fact_code": code,
                    "value": float(raw_v),
                    "source": f"DEF 14A Text ({label})",
                    "quote": plain_text[start:end].strip(),
                })

    # 3. Deterministic House Policy verdicts across standard 3 AGM proposals
    proposals = [
        ("1", "Election of Directors", ResolutionCategory.DIRECTOR_ELECTION),
        ("2", "Advisory Vote on Executive Compensation (Say-on-Pay)", ResolutionCategory.SAY_ON_PAY),
        ("3", "Ratification of Independent Auditor", ResolutionCategory.AUDITOR_RATIFICATION),
    ]
    verdicts = []
    for num, title, cat in proposals:
        dec = evaluate_house_policy(
            PolicyInput(category=cat, proponent="MANAGEMENT", facts=dict(facts))
        )
        verdicts.append({
            "ballot_number": num,
            "title": title,
            "category": cat.value,
            "recommended_direction": dec.recommended_direction.value,
            "triggered_rule_ids": list(dec.triggered_rule_ids),
            "rationale": dec.explanation,
        })

    return {
        "meeting_year": meeting_year,
        "llm_cost_usd": 0.0,
        "facts": facts,
        "evidence": evidence,
        "verdicts": verdicts,
    }
