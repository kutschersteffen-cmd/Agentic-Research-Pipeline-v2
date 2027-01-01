"""The extraction schema generated from a ratified taxonomy version (one per version), and the
theme-run gate that requires it to be released."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from arp.core.errors import ClientInputError
from arp.db.fields import SchemaRegistry
from arp.db.schema_choice import SchemaChoice
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

Metric = Literal["revenue", "capex", "opex", "rd"]
METRICS: tuple[Metric, ...] = ("revenue", "capex", "opex", "rd")
_LABELS = {"revenue": "revenue", "capex": "capital expenditure (CapEx)", "opex": "operating expenditure (OpEx)"}
_NAMES = {"revenue": "revenue share", "capex": "CapEx share", "opex": "OpEx share", "rd": "R&D intensity"}


def schema_id_for(taxonomy_id: str, version: int) -> str:
    return f"sch_{taxonomy_id}_v{version}"


def _taxonomy_id(schema: DataPointSchema) -> str:
    return schema.schema_id.removeprefix("sch_").rsplit("_v", 1)[0]


def field_id_for(schema: DataPointSchema, activity_id: str, metric: Metric) -> str:
    return f"{_taxonomy_id(schema)}_{activity_id}_{metric}_pct"


def _field(taxonomy_id: str, version: int, activity: ActivityDefinition, metric: Metric) -> FieldDefinition:
    if metric == "rd":
        description = (
            f"R&D spend intensity related to the company's investment in: {activity.name} ({activity.in_scope_description})"
        )
        instructions = (
            "Extract an EXPLICITLY stated R&D-spend-as-percentage-of-revenue figure, but only when the "
            "disclosure also names or clearly describes R&D effort specifically tied to this activity (a named "
            "program, product line, or research focus area). Count R&D for this activity only: a company-wide "
            "R&D % is not this value. NEVER estimate, infer, or compute a figure that isn't explicitly stated."
        )
        keywords = [*activity.seed_keywords, "research and development", "R&D"]
    else:
        label = _LABELS[metric]
        description = (
            f"The percentage of the company's total {label} attributable to: {activity.name} ({activity.in_scope_description})"
        )
        instructions = (
            f"Extract an EXPLICITLY stated percentage of total {label} attributable to this specific "
            f"activity, as disclosed by the company (e.g. a stated segment revenue share, a 'X% of revenue came "
            f"from...' statement). Express `value` as a number between 0 and 100 (e.g. 18.5 for 18.5%). If only a "
            f"dollar figure is stated with no percentage and no computable total, leave `value` null and put the "
            f"raw figure in raw_value_text -- NEVER estimate, infer, or compute a percentage from unrelated totals."
        )
        keywords = [*activity.seed_keywords, metric]
    return FieldDefinition(
        field_id=f"{taxonomy_id}_{activity.activity_id}_{metric}_pct",
        name=f"{activity.name}: {_NAMES[metric]}",
        description=description,
        data_type=FieldDataType.PERCENTAGE,
        unit="%",
        extraction_instructions=instructions,
        required=False,
        seed_keywords=keywords,
        version=version,
    )


_EVIDENCE_PREFIX = (
    "Extract only what the company explicitly states about this specific activity, with a verbatim quote. "
    "Never estimate, infer or compute a value."
)
_AMOUNT = "The stated amount for this activity, with currency and fiscal year in raw_value_text; company-wide totals do not count."
_SPENT = "The stated amount spent for this activity, with currency and fiscal year in raw_value_text; planned spending and company-wide totals do not count."
# key -> (name suffix, data type, guidance, keywords); the stage is extracted per company, never preset.
_EVIDENCE: dict[str, tuple[str, FieldDataType, str, list[str]]] = {
    "revenue_amount": ("revenue amount", FieldDataType.CURRENCY_AMOUNT, _AMOUNT, ["revenue", "sales", "turnover"]),
    "capex_amount": ("CapEx / investment amount", FieldDataType.CURRENCY_AMOUNT, _SPENT,
                     ["capital expenditure", "capex", "investment", "invested"]),
    "rd_amount": ("R&D spend amount", FieldDataType.CURRENCY_AMOUNT, _AMOUNT,
                  ["research and development", "R&D", "R&D expenses"]),
    "rd_programme": ("named R&D programme", FieldDataType.STRING,
                     "The name and one-line purpose of an R&D programme, project or research focus tied to this activity.",
                     ["research programme", "research project", "development programme"]),
    "milestone": ("most advanced development milestone", FieldDataType.ENUM,
                  "The most advanced stage the company states it has reached: lab (research, prototype, proof of concept), "
                  "pilot (pilot plant or line), demonstration (demonstrator, field test at scale), first_commercial (first "
                  "commercial unit, first customer delivery, FID), series_production (serial manufacturing, ongoing sales).",
                  ["prototype", "pilot", "demonstrator", "first commercial", "series production"]),
    "capacity": ("installed capacity", FieldDataType.NUMBER,
                 "The capacity that is installed for this activity, with its unit and fiscal year in raw_value_text; planned capacity does not count.",
                 ["capacity", "MW", "GW", "production line", "plant"]),
    "backlog": ("orders / backlog", FieldDataType.CURRENCY_AMOUNT, _AMOUNT, ["order backlog", "order intake", "orders"]),
    "partnerships": ("partnerships, grants, offtake agreements", FieldDataType.STRING,
                     "Each stated partnership, grant or offtake agreement for this activity, separated by '; '.",
                     ["partnership", "joint venture", "grant", "offtake", "agreement"]),
    "news_momentum": ("recent momentum events", FieldDataType.STRING,
                      "Each stated recent event for this activity (launch, partnership, investment, expansion, order), with its "
                      "date, separated by '; '. From the documents given, not from web search.",
                      ["launched", "announced", "signed", "expanded", "commissioned"]),
    "stage_ideation": ("ideation-stage evidence", FieldDataType.BOOLEAN,
                       "True only if a quote shows research, prototype, lab-scale or proof-of-concept work on this activity.",
                       ["research programme", "prototype", "lab-scale", "proof of concept"]),
    "stage_innovation": ("innovation-stage evidence", FieldDataType.BOOLEAN,
                         "True only if a quote shows a pilot, demonstrator, first commercial unit, pre-series production or a first order.",
                         ["pilot plant", "demonstrator", "first commercial", "pre-series", "order", "FID"]),
    "stage_commercial": ("commercial-stage evidence", FieldDataType.BOOLEAN,
                         "True only if a quote shows ongoing sales, segment revenue, series production or a market position.",
                         ["segment revenue", "series production", "capacity", "backlog", "market share"]),
}
EVIDENCE_KEYS: tuple[str, ...] = tuple(_EVIDENCE)
_MILESTONES = ["lab", "pilot", "demonstration", "first_commercial", "series_production"]


def _evidence_field(taxonomy_id: str, version: int, activity: ActivityDefinition, key: str) -> FieldDefinition:
    suffix, data_type, guidance, keywords = _EVIDENCE[key]
    return FieldDefinition(
        field_id=f"{taxonomy_id}_{activity.activity_id}_{key}",
        name=f"{activity.name}: {suffix}",
        description=f"{suffix} for: {activity.name} ({activity.in_scope_description})",
        data_type=data_type,
        unit=None,
        extraction_instructions=f"{_EVIDENCE_PREFIX} {guidance}",
        allowed_values=_MILESTONES if key == "milestone" else None,
        required=False,
        seed_keywords=[*activity.seed_keywords, *keywords],
        version=version,
    )


# --- the values an analyst can switch (spec theme-lab-draft-schema) ----------------------------------------------------------

GROUPS: tuple[tuple[str, str, str], ...] = (
    ("business", "Business activity", "How big is this business today?"),
    ("early", "Early signals", "What is coming before it shows in revenue?"),
    ("growth", "Growth and orders", "Is the business growing or shrinking, and who invests?"),
    ("technology", "Technology and materials", "What does it make itself, and what does it depend on?"),
)
_NOT_RECOMMENDED = {"opex_pct", "rd_pct", "rd_amount"}


@dataclass(frozen=True)
class Value:
    key: str
    group: str
    name: str
    meaning: str

    @property
    def recommended(self) -> bool:
        return self.key not in _NOT_RECOMMENDED

    @property
    def today(self) -> bool:
        return self.key in TODAY_KEYS


_AMOUNT_MEANING = "The stated amount for this activity, with currency and year."
_V = Value
# In the order the window shows them: by group.
VALUES: tuple[Value, ...] = (
    _V("revenue_pct", "business", "Revenue share", "A stated share of revenue from this activity. Never estimated."),
    _V("revenue_amount", "business", "Revenue amount", "The stated amount for this activity, with currency and year. Company totals do not count."),
    _V("revenue_target", "business", "Revenue target", "The revenue the company aims at with this activity, with currency and target year."),
    _V("stage_commercial", "business", "On the market", "Does the company sell it? Yes only if a quote shows ongoing sales or series production."),
    _V("milestone", "early", "Most advanced milestone", "Lab, pilot, demonstration, first commercial or series production."),
    _V("stage_ideation", "early", "Research stage", "Is the company still researching this? Yes only if a quote shows research, a prototype or lab work."),
    _V("stage_innovation", "early", "Pilot stage", "Is the company trying it out? Yes only if a quote shows a pilot, a demonstrator or a first order."),
    _V("rd_programme", "early", "Named R&D programme", "Name and purpose of an R&D programme tied to this activity."),
    _V("programmes", "early", "Named programmes and initiatives", "Name and purpose of each strategy, investment or growth programme tied to this activity."),
    _V("rd_pct", "early", "R&D intensity", "Stated R&D spend as a share of revenue, only with R&D for this activity."),
    _V("rd_amount", "early", "R&D spend amount", "The stated amount for this activity, with currency and year. Company totals do not count."),
    _V("partnerships", "early", "Partnerships, grants, offtake agreements", "Each stated partnership, grant or offtake agreement for this activity."),
    _V("news_momentum", "early", "Recent events", "Launches, investments, expansions and orders, with their date."),
    _V("backlog", "growth", "Orders / backlog", _AMOUNT_MEANING),
    _V("backlog_change_pct", "growth", "Change of order book", "How much the order book of this activity grew or fell in the year."),
    _V("order_intake", "growth", "Order intake", "Orders won in the year for this activity, with currency and year."),
    _V("revenue_change_pct", "growth", "Change of revenue", "How much the revenue of this activity grew or fell in the year."),
    _V("capacity", "growth", "Installed capacity", "The capacity that is installed, with its unit."),
    _V("capacity_planned", "growth", "Planned capacity", "The capacity that is planned or under construction, with its unit and the year it starts."),
    _V("capacity_change_pct", "growth", "Change of capacity", "How much the capacity for this activity grew or shrank in the year."),
    _V("volume", "growth", "Volume produced or sold", "The stated volume for this activity, with unit and year."),
    _V("volume_change_pct", "growth", "Change of volume", "How much more or less of it the company sold in the year."),
    _V("margin_change", "growth", "Change of margin", "Change of the margin of this activity in percentage points."),
    _V("capex_amount", "growth", "CapEx / investment amount", "The stated amount spent for this activity, with currency and year. Company totals do not count."),
    _V("capex_change_pct", "growth", "Change of CapEx", "How much the capital expenditure for this activity grew or fell in the year."),
    _V("capex_planned", "growth", "Planned CapEx", "The investment that is announced or approved but not spent yet, with currency and years."),
    _V("capex_pct", "growth", "CapEx share", "A stated share of capital expenditure for this activity. Never estimated."),
    _V("opex_pct", "growth", "OpEx share", "A stated share of operating expenditure for this activity. Never estimated."),
    _V("process", "technology", "Which process or technology", "Which process the company uses, in the words of the report."),
    _V("main_inputs", "technology", "Main inputs it names", "Which materials, parts or energy the report names as needed."),
    _V("parts", "technology", "Parts it makes itself", "Which of the parts in the graph the company makes itself."),
    _V("materials", "technology", "Materials it names", "Which of the materials in the graph the report names."),
)
VALUE_OF = {v.key: v for v in VALUES}
TODAY_KEYS: tuple[str, ...] = (*(f"{m}_pct" for m in METRICS), *_EVIDENCE)
NEW_KEYS: tuple[str, ...] = (
    "order_intake", "revenue_change_pct", "capacity_change_pct", "volume", "volume_change_pct", "margin_change",
    "process", "main_inputs", "parts", "materials",
    "capacity_planned", "revenue_target", "programmes", "backlog_change_pct", "capex_change_pct", "capex_planned")
SCHEMA_ORDER: tuple[str, ...] = (*TODAY_KEYS, *NEW_KEYS)  # the order of the fields of an activity
ONLY_WITH_GRAPH = ("parts", "materials")  # an activity has them only when the graph names parts or materials for it


@dataclass(frozen=True)
class ActivityFacts:
    """What the approved graph says about one activity; `arp.research` may not read the graph, so the caller passes it in."""

    parts: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()


def applies(key: str, facts: ActivityFacts | None) -> bool:
    if key == "parts":
        return bool(facts and facts.parts)
    if key == "materials":
        return bool(facts and facts.materials)
    return True


def preset_keys(preset: str) -> set[str]:
    return {"recommended": {v.key for v in VALUES if v.recommended}, "today": set(TODAY_KEYS), "all": set(SCHEMA_ORDER), "none": set()}[preset]


_NEW: dict[str, tuple[str, FieldDataType, str, list[str]]] = {
    "order_intake": ("order intake", FieldDataType.CURRENCY_AMOUNT,
                     "Orders won in the fiscal year for this activity, with currency and fiscal year in raw_value_text; "
                     "company-wide totals do not count.", ["order intake", "orders received", "new orders"]),
    "revenue_change_pct": ("change of revenue", FieldDataType.PERCENTAGE,
                           "The stated change of the revenue of this activity against the year before, negative when it fell.",
                           ["revenue growth", "sales growth", "revenue decreased"]),
    "capacity_change_pct": ("change of capacity", FieldDataType.PERCENTAGE,
                            "The stated change of the capacity for this activity against the year before, negative when it fell.",
                            ["capacity increase", "capacity expansion", "capacity reduced"]),
    "volume": ("volume produced or sold", FieldDataType.NUMBER,
               "The stated volume for this activity, with its unit and fiscal year in raw_value_text.",
               ["volume", "units sold", "units produced", "shipments"]),
    "volume_change_pct": ("change of volume", FieldDataType.PERCENTAGE,
                          "The stated change of the volume against the year before, negative when it fell.",
                          ["volume growth", "units sold", "shipments"]),
    "margin_change": ("change of margin, percentage points", FieldDataType.NUMBER,
                      "The stated change of the margin of this activity, or of the segment that is mainly this activity, in percentage points.",
                      ["margin", "operating margin", "EBIT margin"]),
    "process": ("process or technology used", FieldDataType.STRING,
                "Which process or technology the company uses for this activity, in the words of the report, separated by \"; \".",
                ["process", "technology", "production method"]),
    "main_inputs": ("main inputs it names", FieldDataType.STRING,
                    "Which materials, parts or energy the report names as needed for this activity, separated by \"; \".",
                    ["raw materials", "inputs", "supply", "energy"]),
    "capacity_planned": ("planned capacity", FieldDataType.NUMBER,
                         "The capacity that is planned or under construction for this activity, with its unit and the year it starts in raw_value_text; "
                         "capacity that is installed already does not count.", ["planned capacity", "under construction", "expansion", "ramp-up"]),
    "revenue_target": ("revenue target", FieldDataType.CURRENCY_AMOUNT,
                       "The revenue the company aims at with this activity, with currency and target year in raw_value_text; "
                       "revenue already reached does not count.", ["revenue target", "ambition", "aims", "by 2030"]),
    "programmes": ("named programmes and initiatives", FieldDataType.STRING,
                   "The name and purpose of each strategy, investment or growth programme tied to this activity, separated by \"; \"; "
                   "R&D programmes do not count.", ["programme", "initiative", "strategy", "roadmap"]),
    "backlog_change_pct": ("change of order book", FieldDataType.PERCENTAGE,
                           "The stated change of the order book for this activity against the year before, negative when it fell.",
                           ["order book growth", "backlog growth", "backlog decreased"]),
    "capex_change_pct": ("change of CapEx", FieldDataType.PERCENTAGE,
                         "The stated change of the capital expenditure for this activity against the year before, negative when it fell.",
                         ["capex increase", "capex decreased", "investment growth"]),
    "capex_planned": ("planned CapEx", FieldDataType.CURRENCY_AMOUNT,
                      "The investment that is announced or approved but not spent yet for this activity, with currency and years in raw_value_text; "
                      "spending that happened already does not count.", ["planned investment", "approved investment", "announced investment", "FID"]),
    "parts": ("parts it makes itself", FieldDataType.STRING,
              "Which of these the company makes itself: {names}. Separated by \"; \".", ["in-house", "manufactures", "components"]),
    "materials": ("materials it names", FieldDataType.STRING,
                  "Which of these the report names for this activity: {names}. Separated by \"; \".", ["raw materials", "materials", "supply"]),
}


def _new_field(taxonomy_id: str, version: int, activity: ActivityDefinition, key: str, facts: ActivityFacts | None) -> FieldDefinition:
    suffix, data_type, guidance, keywords = _NEW[key]
    names = {"parts": facts.parts if facts else (), "materials": facts.materials if facts else ()}.get(key, ())
    guidance = guidance.format(names="; ".join(names)) if "{names}" in guidance else guidance
    if key == "process" and facts and facts.technologies:
        guidance = f"{guidance} For example: {'; '.join(facts.technologies)}."
    return FieldDefinition(
        field_id=f"{taxonomy_id}_{activity.activity_id}_{key}",
        name=f"{activity.name}: {suffix}",
        description=f"{suffix} for: {activity.name} ({activity.in_scope_description})",
        data_type=data_type,
        unit="%" if data_type == FieldDataType.PERCENTAGE else None,
        extraction_instructions=f"{_EVIDENCE_PREFIX} {guidance}",
        required=False,
        seed_keywords=[*activity.seed_keywords, *keywords],
        version=version,
    )

# --- the template (spec theme-lab-schema-rules): whose number it is, which kind, what it is measured against, its limits ------

NUMERIC = (FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE)
_TARGETS = {"revenue_target", "capacity_planned", "capex_planned"}
_CHANGES = {"revenue_change_pct", "capacity_change_pct", "volume_change_pct", "backlog_change_pct", "capex_change_pct", "margin_change"}
_MEASURED_AGAINST = {"revenue_pct": "total revenue", "rd_pct": "total revenue", "capex_pct": "total capital expenditure", "opex_pct": "total operating expenditure"}
_NON_NEGATIVE = {"revenue_amount", "rd_amount", "backlog", "order_intake", "capacity", "capacity_planned", "volume", "capex_amount", "capex_planned", "revenue_target"}
_AS_PRINTED = {"capacity", "capacity_planned", "volume", "margin_change"}  # companies print another unit; margin_change is in percentage points
_MORE_WORDS = {"revenue_pct": ["share of revenue", "% of sales"], "capex_pct": ["share of capex", "% of capital expenditure"], "opex_pct": ["share of opex", "% of operating expenditure"]}
ONLY_FOR_READING = frozenset(w for words in _MORE_WORDS.values() for w in words)  # they find a value in a report, not a company for the theme
_NOT_THIS = "The company as a whole, and other businesses."


def _limits(key: str) -> CheckConfig:
    if key in _MEASURED_AGAINST:
        return CheckConfig(min_value=0.0, max_value=100.0)
    if key == "margin_change":
        return CheckConfig(min_value=-100.0, max_value=100.0)
    if key in _CHANGES:
        return CheckConfig(min_value=-100.0, max_value=100000.0)
    return CheckConfig(non_negative=True) if key in _NON_NEGATIVE else CheckConfig()


def _with_template(field: FieldDefinition, activity: ActivityDefinition, key: str) -> FieldDefinition:
    """The field with the entries of the template that the code knows: whose value, which kind, measured against, limits, group."""
    number = field.data_type in NUMERIC
    kind = "target" if key in _TARGETS else "change" if key in _CHANGES else "actual"
    words = list(dict.fromkeys([*field.seed_keywords, *_MORE_WORDS.get(key, [])]))
    if len(words) < 3 and activity.name not in words:  # an activity with one search word still gives three
        words.append(activity.name)
    check = (_limits(key) if number else CheckConfig()).model_copy(update={"prior_change_max": 0.5 if number and kind == "actual" else None})
    return field.model_copy(update={
        "group": activity.name[:60], "whose": "part", "part": f"{activity.name}, or the segment that is mainly this activity",
        "part_words": list(dict.fromkeys(activity.seed_keywords)) or [activity.name],
        "does_not_count": (activity.out_of_scope_description or "").strip() or _NOT_THIS, "seed_keywords": words,
        "value_kind": kind if number else None, "measured_against": ("the year before" if key in _CHANGES else _MEASURED_AGAINST.get(key)) if number else None,
        "unit_as_printed": key in _AS_PRINTED, "check_config": check,
    })


def generated_field(
    activity: ActivityDefinition, taxonomy_id: str, version: int, key: str, facts: ActivityFacts | None = None,
) -> FieldDefinition:
    """The field the code generates for one value of one activity."""
    if key.endswith("_pct") and key[:-4] in METRICS:
        field = _field(taxonomy_id, version, activity, key[:-4])
    elif key in _EVIDENCE:
        field = _evidence_field(taxonomy_id, version, activity, key)
    else:
        field = _new_field(taxonomy_id, version, activity, key, facts)
    return _with_template(field, activity, key)


def all_fields_of(activity: ActivityDefinition, taxonomy_id: str, version: int, facts: ActivityFacts | None = None) -> list[FieldDefinition]:
    """Every value the code can generate for the activity (parts and materials only with facts), in schema order."""
    return [generated_field(activity, taxonomy_id, version, k, facts) for k in SCHEMA_ORDER if facts is None or applies(k, facts)]


def generated_fields(
    activity: ActivityDefinition, taxonomy_id: str, version: int, graph_words: list[str] | None, facts: ActivityFacts | None, keys: set[str],
) -> list[FieldDefinition]:
    """The fields of the keys that are on, in schema order. The graph's words widen the seed keywords as in `_activity_fields`."""
    extra = _graph_extras(activity, graph_words or [])
    widened = activity.model_copy(update={"seed_keywords": [*activity.seed_keywords, *extra]}) if extra else activity
    fields = [generated_field(widened, taxonomy_id, version, k, facts) for k in SCHEMA_ORDER if k in keys and applies(k, facts)]
    return [f.model_copy(update={"graph_keywords": extra}) for f in fields] if extra else fields


def activity_fields(activity: ActivityDefinition, taxonomy_id: str, version: int) -> list[FieldDefinition]:
    """The schema fields generated for one activity. The theme funnel reads their names and keywords too, so a
    field added here reaches it with no funnel change."""
    return [generated_field(activity, taxonomy_id, version, f"{m}_pct") for m in METRICS]


def schema_fields_for_activity(schema: DataPointSchema, activity_id: str) -> list[FieldDefinition]:
    """The four percentage fields of this activity, taken from the saved schema body (what `activity_fields` builds)."""
    identifiers = {field_id_for(schema, activity_id, metric) for metric in METRICS}
    return [field for field in schema.fields if field.field_id in identifiers]


def activity_field_set(activity: ActivityDefinition, taxonomy_id: str, version: int) -> list[FieldDefinition]:
    """The 16 fields of one activity in schema order: the four percentage fields, then the 12 evidence fields, filled to the template."""
    return [generated_field(activity, taxonomy_id, version, k) for k in TODAY_KEYS]


def _graph_extras(activity: ActivityDefinition, words: list[str]) -> list[str]:
    """The graph words the activity's own seed keywords do not have yet (compared case-insensitively)."""
    have = {k.casefold() for k in activity.seed_keywords}
    extra = []
    for word in words:
        if word.casefold() not in have:
            have.add(word.casefold())
            extra.append(word)
    return extra


def _activity_fields(activity: ActivityDefinition, taxonomy: Taxonomy, graph_words: dict[str, list[str]] | None) -> list[FieldDefinition]:
    extra = _graph_extras(activity, (graph_words or {}).get(activity.activity_id, []))
    if not extra:
        return activity_field_set(activity, taxonomy.taxonomy_id, taxonomy.version)
    widened = activity.model_copy(update={"seed_keywords": [*activity.seed_keywords, *extra]})
    return [f.model_copy(update={"graph_keywords": extra}) for f in activity_field_set(widened, taxonomy.taxonomy_id, taxonomy.version)]


def build_taxonomy_schema(
    taxonomy: Taxonomy, graph_words: dict[str, list[str]] | None = None, choice: SchemaChoice | None = None,
    facts: dict[str, ActivityFacts] | None = None,
) -> DataPointSchema:
    """Per activity, in activity order: four percentage fields, then the stage evidence fields. Pure: same version, same schema.
    `graph_words` (activity id -> theme-graph words) widens each activity's seed keywords; the added words are `graph_keywords`.
    With a `choice` (and the graph's `facts`), only the values that are on are built, with the new ones after the 16 of today."""
    if taxonomy.status != TaxonomyStatus.RATIFIED:
        raise ValueError(f"Taxonomy {taxonomy.taxonomy_id} v{taxonomy.version} is a draft; ratify it first.")
    if choice is None:
        activity_fields_ = [f for a in taxonomy.theme.activities for f in _activity_fields(a, taxonomy, graph_words)]
    else:
        activity_fields_ = [
            f for a in taxonomy.theme.activities for f in generated_fields(
                a, taxonomy.taxonomy_id, taxonomy.version, (graph_words or {}).get(a.activity_id), (facts or {}).get(a.activity_id),
                keys_on(choice, a.activity_id))]
    return DataPointSchema(
        schema_id=schema_id_for(taxonomy.taxonomy_id, taxonomy.version),
        name=f"{taxonomy.name} v{taxonomy.version}",
        description=f"Generated from taxonomy {taxonomy.taxonomy_id} v{taxonomy.version}.",
        fields=activity_fields_ + [k.model_copy(update={"version": taxonomy.version}) for k in taxonomy.theme.kpis],
    )


def keys_on(choice: SchemaChoice, activity_id: str) -> set[str]:
    """The value keys of the activity that are on: what it has for itself, else what is on for all."""
    own = choice.activities.get(activity_id, {})
    return {k for k in SCHEMA_ORDER if own.get(k, choice.all.get(k, False))}


_LIFECYCLE = {"status", "version", "effective_from"}


def bump_changed_fields(built: DataPointSchema, latest: DataPointSchema | None) -> DataPointSchema:
    """`built` for saving over `latest`: a field whose content differs from the same field there gets that field's version + 1,
    one that does not keeps its version (a released field version never changes)."""
    before = {f.field_id: f for f in latest.fields} if latest else {}

    def versioned(f: FieldDefinition) -> FieldDefinition:
        was = before.get(f.field_id)
        if was is None:
            return f
        same = f.model_dump(exclude=_LIFECYCLE) == was.model_dump(exclude=_LIFECYCLE)
        return f.model_copy(update={"version": was.version if same else was.version + 1})

    return built.model_copy(update={"fields": [versioned(f) for f in built.fields]})


class ThemeRunRefused(ClientInputError):
    """A theme run may not start: `status` is the HTTP status the API answers with."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


THEME_NOT_ALLOWED = "Theme runs start from a taxonomy version: send taxonomy_id, not theme."


def released_run_schema(
    store: TaxonomyStore, registry: SchemaRegistry, taxonomy_id: str, version: int | None,
    *, schema_version: int | None = None,
) -> tuple[Taxonomy, DataPointSchema]:
    """The one gate every theme run passes: a ratified taxonomy version and a released version of its generated
    schema, `schema_version` or else the latest. Returns that taxonomy version and that schema."""
    taxonomy = store.get(taxonomy_id, version)
    if taxonomy is None:
        raise ThemeRunRefused(404, f"Taxonomy not found: {taxonomy_id}")
    if taxonomy.status != TaxonomyStatus.RATIFIED:
        raise ThemeRunRefused(
            409, f"Taxonomy {taxonomy_id} v{taxonomy.version} is a draft; ratify it and release its schema first."
        )
    schema_id = schema_id_for(taxonomy_id, taxonomy.version)
    try:
        schema = registry.get(schema_id, schema_version)
    except KeyError:
        schema = None
    if schema is None or not schema.release_flag:
        name = f"{schema_id} v{schema_version}" if schema_version is not None else schema_id
        raise ThemeRunRefused(409, f"Schema {name} is not released; release it first.")
    return taxonomy, schema
