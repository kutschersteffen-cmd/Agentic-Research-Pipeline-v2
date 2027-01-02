"""Central registry of canonical ARP Agent output formats, ARP dashboard chart catalog,
agent-proposed layout selection, and deterministic OpenUI/dashboard UI block synthesis.

Single source of truth shared by `arp.agent.loop`, `arp.agent.deliverables`,
`arp.agent.answer_files`, `arp.api.routers.agent`, and the frontend (`Ask ARP` + `Agent ARP`).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from arp.agent.answer_export import answer_figures, answer_tables, company_names, format_value

OutputFormatId = Literal[
    "executive_brief",
    "voting_executive_summary",
    "issuer_dossier",
    "portfolio_table",
    "vote_rationale",
    "rfp_answer",
    "client_voice_report",
    "data_extract",
    "deck_storyline",
]

DashboardChartId = Literal[
    "bar",
    "line",
    "ranking",
    "lollipop",
    "donut",
    "waffle",
    "treemap",
    "scatter",
    "stacked",
    "heatmap",
    "small",
    "diverging",
    "waterfall",
    "flow",
    "table",
]

_FORMAT_SUFFIX_RE = re.compile(r"\s*\[Output format:\s*([^\]]+)\]\s*$", re.IGNORECASE)
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?$")


@dataclass(frozen=True)
class DashboardChartSpec:
    id: DashboardChartId
    label: str
    label_de: str
    category: Literal["comparison", "time", "composition", "distribution", "process", "table"]
    best_for: str


DASHBOARD_CHARTS: tuple[DashboardChartSpec, ...] = (
    DashboardChartSpec("ranking", "Ranking", "Ranking", "comparison", "Ordered comparison of companies, sectors or items"),
    DashboardChartSpec("bar", "Bars", "Balken", "comparison", "Side-by-side category or multi-series comparison"),
    DashboardChartSpec("lollipop", "Lollipop", "Lollipop", "comparison", "Clean ranked comparison with low ink density"),
    DashboardChartSpec("line", "Line", "Linie", "time", "Trends across years or reporting periods"),
    DashboardChartSpec("diverging", "Diverging", "Divergierend", "comparison", "Two-way comparison (e.g. portfolio vs benchmark or for vs against)"),
    DashboardChartSpec("donut", "Donut", "Donut", "composition", "Part-to-whole shares (up to 6 segments)"),
    DashboardChartSpec("waffle", "Waffle", "Waffle", "composition", "Exact percentage share on a 10x10 grid"),
    DashboardChartSpec("treemap", "Treemap", "Treemap", "composition", "Proportional weights across holdings or themes"),
    DashboardChartSpec("stacked", "100% stacked", "100 % gestapelt", "composition", "Split composition across multiple groups"),
    DashboardChartSpec("heatmap", "Heat map", "Heatmap", "distribution", "Intensity matrix across two dimensions"),
    DashboardChartSpec("small", "Small multiples", "Small Multiples", "distribution", "Parallel series or periods on aligned scales"),
    DashboardChartSpec("scatter", "Scatter", "Streudiagramm", "distribution", "Two-variable relationship (e.g. risk vs exposure)"),
    DashboardChartSpec("waterfall", "Waterfall", "Wasserfall", "comparison", "Bridge from start total through signed deltas to end total"),
    DashboardChartSpec("flow", "Flow", "Prozessfluss", "process", "Decision path or workflow steps"),
    DashboardChartSpec("table", "Table", "Tabelle", "table", "Exact row-by-row values without visual aggregation"),
)

DASHBOARD_CHART_MAP: dict[str, DashboardChartSpec] = {c.id: c for c in DASHBOARD_CHARTS}


@dataclass(frozen=True)
class DeckPreset:
    profile: Literal["executive", "client_pitch", "committee", "workshop"]
    purpose: Literal["recommendation", "review", "process", "briefing"]
    detail: Literal["concise", "balanced", "comprehensive"]
    max_slides: int


@dataclass(frozen=True)
class OutputFormatSpec:
    id: OutputFormatId
    label: str
    label_de: str
    description: str
    disclosure_mode: Literal["internal", "external"]
    sections_en: tuple[str, ...]
    sections_de: tuple[str, ...]
    preferred_charts: tuple[DashboardChartId, ...]
    default_blocks: tuple[str, ...]
    deck_preset: DeckPreset
    writing_guidance: str
    aliases: tuple[str, ...] = ()


OUTPUT_FORMATS: tuple[OutputFormatSpec, ...] = (
    OutputFormatSpec(
        id="executive_brief",
        label="Executive Brief",
        label_de="Executive Brief",
        description="Universal 3-part Executive Summary: Bottom line, Drivers & house stance, and granular per-company Details, evidence & figures.",
        disclosure_mode="internal",
        sections_en=("Bottom line", "Drivers & house stance", "Details, evidence & figures"),
        sections_de=("Kernaussage", "Erklärungen & Hausposition", "Details, Evidenz & Zahlen"),
        preferred_charts=("ranking", "bar", "line", "diverging"),
        default_blocks=("kpi_grid", "dashboard_chart", "callout", "data_table", "action_card"),
        deck_preset=DeckPreset("executive", "recommendation", "concise", 8),
        writing_guidance=(
            "Follow the 3-part executive summary structure: (1) one summarizing lead statement with headline figure; "
            "(2) concise explanations, key drivers, and house stance; "
            "(3) precise granular breakdown of evidence and figures per company/entity, ending with any data caveats or next actions."
        ),
        aliases=("executive brief", "executive summary", "brief", "bluf"),
    ),
    OutputFormatSpec(
        id="voting_executive_summary",
        label="Voting Executive Summary",
        label_de="Voting Executive Summary",
        description="Standard 4-section proxy voting summary with against-management breakdown and trend.",
        disclosure_mode="internal",
        sections_en=("Bottom line", "Themes", "Notable votes", "Trend"),
        sections_de=("Kernaussage", "Themen", "Auffällige Abstimmungen", "Entwicklung"),
        preferred_charts=("ranking", "diverging", "bar", "line"),
        default_blocks=("kpi_grid", "dashboard_chart", "callout", "data_table"),
        deck_preset=DeckPreset("committee", "review", "balanced", 10),
        writing_guidance="State first whose votes are reported (house funds vs public N-PX). Never invent rationales when none are stored.",
        aliases=("voting executive summary", "voting summary", "proxy summary"),
    ),
    OutputFormatSpec(
        id="issuer_dossier",
        label="Issuer Dossier",
        label_de="Emittenten-Dossier",
        description="Single-company briefing covering snapshot, financials/ESG, voting, engagements, and talking points.",
        disclosure_mode="internal",
        sections_en=("Snapshot & governance", "Key financial & ESG figures", "Voting & engagements", "Transition & risks", "Talking points"),
        sections_de=("Überblick & Governance", "Finanz- & ESG-Kennzahlen", "Abstimmungen & Engagements", "Transition & Risiken", "Gesprächspunkte"),
        preferred_charts=("bar", "lollipop", "line", "table"),
        default_blocks=("entity_card", "kpi_grid", "dashboard_chart", "timeline", "data_table", "action_card"),
        deck_preset=DeckPreset("committee", "briefing", "balanced", 10),
        writing_guidance="Keep facts per period end with unit and trust tier; separate issuer commitments from verified outcomes.",
        aliases=("issuer dossier", "company dossier", "dossier", "company brief"),
    ),
    OutputFormatSpec(
        id="portfolio_table",
        label="Portfolio Table",
        label_de="Portfolio-Tabelle",
        description="Coverage KPIs, ranked comparison table, and visual distribution for screening or attribution.",
        disclosure_mode="internal",
        sections_en=("Coverage & methodology", "Ranked comparison", "Outliers & data gaps"),
        sections_de=("Abdeckung & Methodik", "Vergleich & Ranking", "Ausreißer & Datenlücken"),
        preferred_charts=("ranking", "treemap", "bar", "lollipop", "donut"),
        default_blocks=("kpi_grid", "dashboard_chart", "data_table"),
        deck_preset=DeckPreset("committee", "review", "balanced", 10),
        writing_guidance="Report covered weight/companies vs total scope explicitly; keep raw numeric precision in the table.",
        aliases=("portfolio table", "screening table", "ranking table"),
    ),
    OutputFormatSpec(
        id="vote_rationale",
        label="Vote Rationale",
        label_de="Abstimmungsbegründung",
        description="Structured proxy vote rationale referencing house guideline rules and linked engagement objectives.",
        disclosure_mode="external",
        sections_en=("Vote & management alignment", "Guideline reference", "Stored rationale", "Linked engagement objectives"),
        sections_de=("Votum & Abweichung", "Richtlinien-Referenz", "Gespeicherte Begründung", "Verknüpfte Engagement-Ziele"),
        preferred_charts=("diverging", "bar", "table"),
        default_blocks=("kpi_grid", "callout", "data_table"),
        deck_preset=DeckPreset("committee", "review", "concise", 6),
        writing_guidance="Cite exact item numbers, dates and stored rationales; explicitly state when a public N-PX filing carries no rationale.",
        aliases=("vote rationale", "proxy rationale", "voting rationale"),
    ),
    OutputFormatSpec(
        id="rfp_answer",
        label="RFP / Client Answer",
        label_de="RFP / Kundenantwort",
        description="Client-safe prose anchored in verified counts and RFP library entries with strict Disclosure Guard.",
        disclosure_mode="external",
        sections_en=("Client-safe summary", "Verified figures", "Process & governance", "Scope & validity"),
        sections_de=("Kernaussage (Client-Safe)", "Verifizierte Kennzahlen", "Prozess & Governance", "Scope & Gültigkeit"),
        preferred_charts=("donut", "waffle", "bar", "table"),
        default_blocks=("kpi_grid", "callout", "dashboard_chart", "action_card"),
        deck_preset=DeckPreset("client_pitch", "briefing", "concise", 8),
        writing_guidance="STRICT EXTERNAL DISCLOSURE: never imply acting in concert, MNPI, or sole/post-hoc causality; mask unvalidated L3+ items.",
        aliases=("rfp / client answer", "rfp answer", "rfp", "ddq", "client answer"),
    ),
    OutputFormatSpec(
        id="client_voice_report",
        label="Client VOICE Report",
        label_de="Client VOICE Report",
        description="External UKSC / SRD II / SFDR stewardship output with mandatory L3 masking and methodology footnote.",
        disclosure_mode="external",
        sections_en=("Coverage KPIs", "FIR VOICE overview", "Verifiable outcomes", "Methodology & L3 masking"),
        sections_de=("Abdeckungs-KPIs", "FIR-VOICE-Übersicht", "Verifizierbare Ergebnisse", "Methodik & L3-Maskierung"),
        preferred_charts=("stacked", "donut", "bar", "table"),
        default_blocks=("kpi_grid", "callout", "dashboard_chart", "data_table"),
        deck_preset=DeckPreset("client_pitch", "review", "balanced", 10),
        writing_guidance="HARD-LOCK audience=external: state excluded_dialogues_count and masked_l3_count; avoid causal engagement claims.",
        aliases=("client voice report", "voice report", "uksc report"),
    ),
    OutputFormatSpec(
        id="data_extract",
        label="Data Extract",
        label_de="Datenextrakt",
        description="Compact scope note plus full structured dataset ready for Excel/CSV/JSON downstream work.",
        disclosure_mode="internal",
        sections_en=("Scope & units", "Extracted dataset", "Missing values & trust tiers"),
        sections_de=("Scope & Einheiten", "Extrahierter Datensatz", "Fehlende Werte & Trust-Tiers"),
        preferred_charts=("table", "bar", "ranking"),
        default_blocks=("kpi_grid", "data_table"),
        deck_preset=DeckPreset("workshop", "review", "comprehensive", 12),
        writing_guidance="Keep prose minimal; prioritize complete columns, exact units, period ends, and missing-value transparency.",
        aliases=("data extract", "extract", "raw data", "csv"),
    ),
    OutputFormatSpec(
        id="deck_storyline",
        label="Deck Storyline",
        label_de="Präsentations-Storyline",
        description="Slide-by-slide house-deck outline mapped to the 10 typed Visual components ready for Present mode.",
        disclosure_mode="internal",
        sections_en=("Deck goal & profile", "Slide-by-slide storyline", "Visual & dataset mapping", "Next step: build deck"),
        sections_de=("Deck-Ziel & Profil", "Slide-für-Slide Storyline", "Visual- & Datenzuordnung", "Nächster Schritt: Deck bauen"),
        preferred_charts=("ranking", "line", "waterfall", "flow"),
        default_blocks=("kpi_grid", "dashboard_chart", "timeline", "action_card"),
        deck_preset=DeckPreset("executive", "recommendation", "concise", 8),
        writing_guidance="Write action headlines (verb + number). Map each slide to one of the 10 house Visual types (kpi_row, chart, comparison_table, two_column, points, flow, next_steps).",
        aliases=("deck storyline", "presentation", "slide deck", "storyline", "house deck"),
    ),
)

FORMAT_MAP: dict[str, OutputFormatSpec] = {f.id: f for f in OUTPUT_FORMATS}
_ALIAS_MAP: dict[str, OutputFormatSpec] = {}
for _fmt in OUTPUT_FORMATS:
    _ALIAS_MAP[_fmt.id.casefold()] = _fmt
    _ALIAS_MAP[_fmt.label.casefold()] = _fmt
    _ALIAS_MAP[_fmt.label_de.casefold()] = _fmt
    for _alias in _fmt.aliases:
        _ALIAS_MAP[_alias.casefold()] = _fmt


def parse_explicit_format(question: str, explicit_id: str | None = None) -> OutputFormatSpec | None:
    """Resolve an explicitly selected format id or trailing `[Output format: ...]` suffix."""
    if explicit_id:
        found = _ALIAS_MAP.get(explicit_id.strip().casefold())
        if found is not None:
            return found
    match = _FORMAT_SUFFIX_RE.search(question or "")
    if not match:
        return None
    return _ALIAS_MAP.get(match.group(1).strip().casefold())


def catalog_payload() -> dict[str, Any]:
    """Full machine-readable catalog for `GET /api/agent/output-formats`."""
    return {
        "formats": [
            {
                **asdict(f),
                "sections_en": list(f.sections_en),
                "sections_de": list(f.sections_de),
                "preferred_charts": list(f.preferred_charts),
                "default_blocks": list(f.default_blocks),
                "deck_preset": asdict(f.deck_preset),
            }
            for f in OUTPUT_FORMATS
        ],
        "charts": [asdict(c) for c in DASHBOARD_CHARTS],
    }


def _infer_format_from_context(
    question: str,
    context: dict[str, Any] | None,
    capability: str | None,
) -> tuple[OutputFormatSpec, str]:
    q = _FORMAT_SUFFIX_RE.sub("", question or "").casefold()
    ctx = context or {}
    doc = ctx.get("document") if isinstance(ctx.get("document"), dict) else {}
    if doc.get("kind") == "rfp" or any(k in q for k in ("rfp", "ddq", "questionnaire", "client answer")):
        return FORMAT_MAP["rfp_answer"], "RFP/client context detected (strict external disclosure)"
    if capability == "query_voice_ledger" or "voice" in q or "uksc" in q or "srd ii" in q:
        return FORMAT_MAP["client_voice_report"], "FIR VOICE / regulatory stewardship output detected"
    if any(k in q for k in ("deck", "präsentation", "presentation", "slides", "folien", "storyline")):
        return FORMAT_MAP["deck_storyline"], "Presentation / slide storyline requested"
    if any(k in q for k in ("csv", "excel", "extract", "rohdaten", "datenextrakt")):
        return FORMAT_MAP["data_extract"], "Raw structured data extract requested"
    if capability == "query_votes":
        if any(k in q for k in ("rationale", "begründung", "warum", "grund", "why")):
            return FORMAT_MAP["vote_rationale"], "Vote rationale & alignment breakdown"
        return FORMAT_MAP["voting_executive_summary"], "Proxy voting summary across meetings & themes"
    if capability in ("aggregate_holdings", "query_companies") or any(k in q for k in ("portfolio", "top ", "ranking", "vergleich", "compare", "waci", "pcaf")):
        return FORMAT_MAP["portfolio_table"], "Multi-issuer comparison / portfolio aggregation"
    if ctx.get("company_id") or capability in ("query_stewardship_brief", "query_transition_plan"):
        return FORMAT_MAP["issuer_dossier"], "Single-issuer briefing context"
    return FORMAT_MAP["executive_brief"], "Default decision-ready executive summary"


def _analyze_table_for_chart(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Inspect a tabular result and build a `WidgetChart`-compatible figure + compatibility offer."""
    if not rows or not isinstance(rows[0], dict):
        return None
    keys = [k for k in rows[0] if k not in ("provenance", "citations")]
    label_col = next(
        (k for k in keys if any(isinstance(r.get(k), str) and r.get(k) for r in rows[:10])),
        keys[0] if keys else None,
    )
    num_cols = [
        k for k in keys
        if k != label_col and any(isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) for r in rows[:20])
    ]
    if not label_col or not num_cols:
        return None
    chosen_cols = num_cols[:3]
    trimmed = rows[:15]
    labels = [str(r.get(label_col) or "—") for r in trimmed]
    over_time = len(labels) >= 2 and all(_YEAR_RE.match(lbl.strip()) for lbl in labels)
    vals_first = [r.get(chosen_cols[0]) for r in trimmed if isinstance(r.get(chosen_cols[0]), (int, float))]
    all_non_neg = bool(vals_first) and all(v >= 0 for v in vals_first)
    additive = all_non_neg and (
        any(tok in chosen_cols[0].casefold() for tok in ("weight", "share", "pct", "count", "votes", "items", "total", "emissions"))
        or len(trimmed) <= 8
    )
    has_neg = any(isinstance(r.get(c), (int, float)) and r.get(c) < 0 for r in trimmed for c in chosen_cols)
    figure_rows = [
        {
            "key": f"{idx}-{lbl}",
            "label": lbl,
            "values": [
                float(r[c]) if isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) else None
                for c in chosen_cols
            ],
        }
        for idx, (r, lbl) in enumerate(zip(trimmed, labels, strict=True))
    ]
    series = [{"name": c.replace("_", " ").title(), "color": idx} for idx, c in enumerate(chosen_cols)]
    return {
        "label_col": label_col,
        "num_cols": chosen_cols,
        "figure": {
            "title": f"{chosen_cols[0].replace('_', ' ').title()} by {label_col.replace('_', ' ').title()}",
            "rows": figure_rows,
            "series": series,
            "ordered": over_time,
            "overTime": over_time,
            "additive": additive,
            "compared": len(chosen_cols) > 1,
        },
        "offer": {
            "compared": len(chosen_cols),
            "overTime": over_time,
            "additive": additive,
            "splits": len(chosen_cols) > 1,
            "hasNegative": has_neg,
        },
    }


def compatible_charts(offer: dict[str, Any]) -> list[DashboardChartId]:
    """Mirror `frontend/src/components/charts/widget/figure.ts::whyNot` so user switches never break."""
    over_time = bool(offer.get("overTime"))
    compared = int(offer.get("compared") or 1)
    additive = bool(offer.get("additive"))
    splits = bool(offer.get("splits"))
    has_neg = bool(offer.get("hasNegative"))

    allowed: list[DashboardChartId] = []
    if over_time:
        allowed.extend(["line", "bar", "heatmap", "small"])
    else:
        allowed.extend(["ranking", "bar", "lollipop"])
        if compared == 2:
            allowed.append("diverging")
        if additive and compared <= 2:
            allowed.extend(["donut", "waffle", "treemap"])
        if additive and (compared >= 2 or splits):
            allowed.append("stacked")
        if compared >= 2 or splits:
            allowed.extend(["heatmap", "small"])
        if has_neg and compared == 1:
            allowed.append("waterfall")
    allowed.append("table")
    return allowed


def _pick_chart(spec: OutputFormatSpec, offer: dict[str, Any] | None) -> tuple[DashboardChartId, list[DashboardChartId]]:
    if not offer:
        return "table", ["table"]
    allowed = compatible_charts(offer)
    for pref in spec.preferred_charts:
        if pref in allowed:
            return pref, allowed
    return allowed[0], allowed


def _summary_chart_table(result: Any) -> tuple[str, list[dict[str, Any]]] | None:
    """Derive a chartable aggregate table from nested `summary.by_subject` or `summary.by_year` (e.g. `query_votes`)."""
    if not isinstance(result, dict):
        return None
    summary = result.get("summary")
    if not isinstance(summary, dict):
        return None
    by_subj = summary.get("by_subject")
    if isinstance(by_subj, list) and by_subj:
        totals: dict[str, dict[str, Any]] = {}
        for row in by_subj:
            if not isinstance(row, dict) or not row.get("company"):
                continue
            label = str(row["company"]).strip()
            norm = label.casefold()
            bucket = totals.setdefault(norm, {"company": label, "against_management": 0, "items": 0})
            bucket["against_management"] += int(row.get("against_management") or 0)
            bucket["items"] += int(row.get("items") or 0)
        if totals:
            ranked = sorted(totals.values(), key=lambda r: (-r["against_management"], -r["items"], r["company"]))
            return "Votes by Company", ranked
    by_year = summary.get("by_year")
    if isinstance(by_year, dict) and by_year:
        rows = [
            {
                "year": str(yr),
                "against_management": int(vals.get("against_management") or vals.get("against_management_count") or 0),
                "items": int(vals.get("items") or vals.get("total_items") or 0),
            }
            for yr, vals in sorted(by_year.items())
            if isinstance(vals, dict)
        ]
        if rows:
            return "Votes by Year", rows
    return None


def _pick_chartable_table(result: Any, tables: list[tuple[str, list[dict[str, Any]]]]) -> tuple[str, list[dict[str, Any]], dict[str, Any]] | None:
    for tbl_title, rows in tables:
        analyzed = _analyze_table_for_chart(rows)
        if analyzed is not None:
            return tbl_title, rows, analyzed
    summary_tbl = _summary_chart_table(result)
    if summary_tbl is not None:
        analyzed = _analyze_table_for_chart(summary_tbl[1])
        if analyzed is not None:
            return summary_tbl[0], summary_tbl[1], analyzed
    return None


def propose_output(
    question: str,
    context: dict[str, Any] | None = None,
    capability: str | None = None,
    result: Any = None,
    *,
    explicit_format: str | None = None,
    chosen_chart: str | None = None,
) -> dict[str, Any]:
    """Return the agent's proposed output format + dashboard chart + user-selectable alternatives."""
    explicit = parse_explicit_format(question, explicit_format)
    inferred, reason = _infer_format_from_context(question, context, capability)
    selected = explicit or inferred
    tables = answer_tables(result, company_names(result)) if result is not None else []
    picked = _pick_chartable_table(result, tables) if result is not None else None
    analyzed = picked[2] if picked else None
    proposed_chart, allowed_charts = _pick_chart(selected, analyzed["offer"] if analyzed else None)
    active_chart: str = chosen_chart if chosen_chart in allowed_charts else proposed_chart

    return {
        "proposed_format": inferred.id,
        "selected_format": selected.id,
        "format_label": selected.label,
        "format_label_de": selected.label_de,
        "format_locked": explicit is not None,
        "reason": f"User selected {selected.label}" if explicit else reason,
        "disclosure_mode": selected.disclosure_mode,
        "sections_en": list(selected.sections_en),
        "sections_de": list(selected.sections_de),
        "proposed_chart": proposed_chart,
        "selected_chart": active_chart,
        "allowed_charts": allowed_charts,
        "deck_preset": asdict(selected.deck_preset),
        "alternatives": [
            {
                "id": f.id,
                "label": f.label,
                "label_de": f.label_de,
                "description": f.description,
                "disclosure_mode": f.disclosure_mode,
                "recommended": f.id == inferred.id,
            }
            for f in OUTPUT_FORMATS
        ],
    }


def infer_format(
    question: str,
    context: dict[str, Any] | None = None,
    capability: str | None = None,
) -> OutputFormatSpec:
    """Return the agent's inferred canonical output format for a question/context."""
    spec, _reason = _infer_format_from_context(question, context, capability)
    return spec


_EXEMPLARS_DIR = Path(__file__).parent / "exemplars"
_MAX_EXEMPLAR_CHARS = 1800


def load_exemplar(format_id: str, lang: str = "English") -> str | None:
    """Load an optional gold-standard few-shot exemplar for `format_id` from `arp/agent/exemplars/`."""
    safe_id = re.sub(r"[^a-z0-9_-]", "", format_id.casefold())
    if not safe_id:
        return None
    lang_code = "de" if lang.casefold().startswith(("ger", "de")) else "en"
    candidates = (
        _EXEMPLARS_DIR / f"{safe_id}.{lang_code}.md",
        _EXEMPLARS_DIR / f"{safe_id}.md",
    )
    for path in candidates:
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            return text[:_MAX_EXEMPLAR_CHARS] if text else None
    return None


def prompt_rules(spec: OutputFormatSpec, lang: str = "English", *, include_exemplar: bool = True) -> str:
    """System-prompt directive enforcing the universal 3-part Executive Summary backbone, anti-slop rules, and gold-standard exemplar."""
    german = lang.casefold().startswith("ger") or lang.casefold().startswith("de")
    sections = spec.sections_de if german else spec.sections_en
    headings = ", ".join(f"`## {h}`" for h in sections)
    backbone = (
        "Grundprinzip für jede Antwort: "
        "(1) Kernaussage/Resultat als präziser zusammenfassender Einleitungssatz; "
        "(2) Erklärungen, Kerntreiber und Hausposition; "
        "(3) Details, Evidenz & Zahlen mit präziser granularer Zerlegung pro Unternehmen/Einheit, wo Daten vorliegen. "
        "Stil (Anti-Slop): Aktiv statt Passiv, klare Verben und Ziffern, keine Ausrufezeichen, keine Floskeln "
        "(kein maßgeblich/ganzheitlich/dynamisches Umfeld/es lässt sich festhalten/robust/leverage/landscape, kein 'nicht nur X, sondern Y'); "
        "kanonische Schreibweise (StewardIQ, ProxyBeacon, VOICE, WACI, PCAF, SBTi)."
        if german
        else "Universal answer principle: "
        "(1) Bottom line/result as one concise summarizing opening sentence; "
        "(2) explanations, key drivers, and house stance; "
        "(3) details, evidence & figures with a precise granular breakdown per company/entity where data is available. "
        "Style (Anti-Slop): plain active verbs and digits, no exclamation marks, no stock filler "
        "(no robust/landscape/leverage/pivotal/seamless/holistic/delve, no 'not just X, but Y'); "
        "canonical spelling (StewardIQ, ProxyBeacon, VOICE, WACI, PCAF, SBTi)."
    )
    strict = (
        " HARD-LOCK: Output must be strictly external/client-safe (formal register, mask unvalidated L3+, no causal or acting-in-concert wording)."
        if spec.disclosure_mode == "external"
        else ""
    )
    exemplar = load_exemplar(spec.id, lang) if include_exemplar else None
    exemplar_note = (
        f"\n\nGold-standard style & structure reference (match density and tone, never copy its sample figures):\n```markdown\n{exemplar}\n```"
        if exemplar
        else ""
    )
    return (
        f"Output format `{spec.label}`: structure the Markdown answer in {'German' if german else 'English'} "
        f"using these exact `##` sections in order: {headings}. "
        f"{backbone} {spec.writing_guidance}{strict}{exemplar_note}"
    )


def _build_timeline_items(tables: list[tuple[str, list[dict[str, Any]]]]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for _title, rows in tables:
        if not rows:
            continue
        date_col = next((k for k in rows[0] if "date" in k.casefold() or k.casefold() in ("started_at", "period_end")), None)
        title_col = next((k for k in rows[0] if k != date_col and any(tok in k.casefold() for tok in ("issuer", "company", "description", "theme", "title", "name"))), None)
        if not date_col or not title_col:
            continue
        for row in rows[:8]:
            dval = row.get(date_col)
            if not dval:
                continue
            detail_parts = [f"{k}: {row[k]}" for k in ("vote", "status", "severity", "against_management") if row.get(k) not in (None, "")]
            items.append({
                "date": str(dval)[:10],
                "title": str(row.get(title_col) or "—")[:120],
                "detail": " · ".join(detail_parts),
            })
        if items:
            break
    return items


def synthesize_blocks(
    payload: dict[str, Any],
    proposal: dict[str, Any],
    *,
    chosen_chart: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic OpenUI + ARP-Dashboard UI blocks from a turn payload and output proposal."""
    blocks: list[dict[str, Any]] = []
    result = payload.get("result")
    figs = answer_figures(result)
    tables = answer_tables(result, company_names(result)) if result is not None else []

    if figs:
        blocks.append({
            "block_id": "out-kpi-grid",
            "tier": 1,
            "kind": "kpi_grid",
            "title": f"{proposal['format_label']} · Key Figures",
            "position": "inline",
            "data": {"items": [{"label": lbl, "value": format_value(k, v)} for k, lbl, v in figs[:8]]},
        })

    if proposal.get("disclosure_mode") == "external":
        blocks.append({
            "block_id": "out-disclosure-callout",
            "tier": 1,
            "kind": "callout",
            "title": "External Disclosure Mode",
            "position": "inline",
            "data": {
                "tone": "amber",
                "text": "Client-safe output active: Disclosure Guard enforced and unvalidated L3+ items masked.",
            },
        })

    if isinstance(result, dict):
        summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        reasons = summary.get("reasons") if isinstance(summary.get("reasons"), dict) else {}
        without_reason = reasons.get("without_published_reason") or 0
        if without_reason:
            blocks.append({
                "block_id": "out-epistemic-callout",
                "tier": 1,
                "kind": "callout",
                "title": "Stored Rationale Coverage",
                "position": "inline",
                "data": {
                    "tone": "info",
                    "text": f"{without_reason} vote(s) against management have no stored rationale in this dataset (e.g. public SEC Form N-PX).",
                },
            })

    picked = _pick_chartable_table(result, tables) if result is not None else None
    if picked:
        chart_title, chart_rows, analyzed = picked
        allowed = compatible_charts(analyzed["offer"])
        proposed = proposal.get("proposed_chart") or allowed[0]
        selected = chosen_chart if chosen_chart in allowed else (proposal.get("selected_chart") or proposed)
        blocks.append({
            "block_id": "out-dashboard-chart",
            "tier": 1,
            "kind": "dashboard_chart",
            "title": chart_title,
            "position": "inline",
            "data": {
                "figure": analyzed["figure"],
                "proposed_chart": proposed,
                "selected_chart": selected,
                "allowed_charts": allowed,
                "rows": chart_rows[:100],
            },
        })

    timeline_items = _build_timeline_items(tables)
    if timeline_items and proposal.get("selected_format") in ("issuer_dossier", "voting_executive_summary", "deck_storyline"):
        blocks.append({
            "block_id": "out-timeline",
            "tier": 1,
            "kind": "timeline",
            "title": "Chronology",
            "position": "inline",
            "data": {"items": timeline_items},
        })

    for idx, (tbl_title, rows) in enumerate(tables[:3]):
        if not rows:
            continue
        blocks.append({
            "block_id": f"out-table-{idx}",
            "tier": 1,
            "kind": "data_table",
            "title": tbl_title,
            "position": "inline",
            "data": {"rows": rows[:100]},
        })

    return blocks
