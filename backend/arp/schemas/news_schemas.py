"""The schemas of the three readers of news and mentions (spec schema-per-extraction, slice 5): topic tags, article classification, relevance
of a search result. They read no number; the schema carries what each choice means and the reader pins the choices."""

from __future__ import annotations

from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.emerging_themes import ActionType, ContradictionType, MaterialityCategory
from arp.schemas.template_fill import NOTE

TAGS_ID = "sch_news_topic_tags"
CONTROVERSY_ID = "sch_news_controversy"
RELEVANCE_ID = "sch_news_relevance"
_ITEM = ("one topic of the item", ["topic", "claim", "item"])
_ARTICLE = ("one news article", ["article", "headline", "excerpt"])
_RESULT = ("one search result", ["result", "headline", "snippet"])


def _field(field_id: str, name: str, kind: FieldDataType, meaning: str, words: list[str], group: str, scope: tuple[str, list[str]],
           choices: list[str] | None = None, does_not_count: str | None = None) -> FieldDefinition:
    return FieldDefinition(
        field_id=field_id, name=name, data_type=kind, allowed_values=choices, description=meaning, extraction_instructions=meaning,
        seed_keywords=words, whose="part", part=scope[0], part_words=scope[1], group=group, does_not_count=does_not_count)


def build_topic_tags_schema() -> DataPointSchema:
    scope = _ITEM
    fields = [
        _field("nt_label", "Topic label", FieldDataType.STRING,
               'A short 2-5 word label for the topic itself, such as "solid-state battery commercialization"; never a broad market category like "batteries" or "energy".',
               ["topic", "label", "technology"], "Topic", scope),
        _field("nt_claim", "Claim", FieldDataType.STRING, "One sentence stating the specific fact the item reports.", ["claim", "announced", "reports"], "Topic", scope),
        _field("nt_entity_names", "Companies named", FieldDataType.STRING,
               "Company or issuer names mentioned in connection with the topic, exactly as they appear in the text.", ["company", "issuer", "names"], "Topic", scope),
        _field("nt_action_type", "Kind of action", FieldDataType.ENUM,
               "What kind of concrete action the claim describes: capex = a capital investment, facility or project commitment; hiring = workforce or technical hiring; "
               "orders = a purchase order, backlog or contract win; capacity = a production or capacity expansion or utilization change; partnership = a joint venture, "
               "alliance or supply agreement; other = no concrete action (an opinion, a forecast, a routine mention, a regulatory announcement with no company action yet). "
               "Judge only from what the claim states.", ["capex", "hiring", "orders", "capacity"], "Evidence", scope, [a.value for a in ActionType]),
        _field("nt_materiality", "Financial link", FieldDataType.ENUM,
               "What financial-statement line item or risk category the claim links to: revenue = new sales, contracts or demand; margin = cost structure or profitability; "
               "cash_flow = cash generation or spend; assets = balance-sheet items, facilities or capacity; risk = a stated or implied risk exposure; none = no such link "
               "is stated or implied. Judge only from what is stated.", ["revenue", "margin", "cash flow", "risk"], "Evidence", scope, [m.value for m in MaterialityCategory]),
        _field("nt_contradiction", "Counter-evidence", FieldDataType.ENUM,
               "What kind of negative evidence the claim describes: delay = a project, launch or timeline pushed back; cancellation = a project, order or commitment called off; "
               "impairment = a write-down or asset impairment; target_withdrawal = a company withdrawing or missing a stated target or guidance; none = none of these.",
               ["delay", "cancellation", "impairment", "withdrawn"], "Evidence", scope, [c.value for c in ContradictionType])]
    return DataPointSchema(
        schema_id=TAGS_ID, name="News and mention topic tags", fields=fields,
        description=f"What one short news, filing or regulatory item says about a business or market topic. {NOTE}")


def build_controversy_schema() -> DataPointSchema:
    scope = _ARTICLE
    fields = [
        _field("nc_relevant", "Climate or ESG controversy", FieldDataType.BOOLEAN,
               "Whether the article is relevant to climate or ESG controversy for an investment portfolio: oil spills, greenwashing findings, major regulatory action on "
               "emissions, climate litigation, supply-chain sourcing controversies. Routine business news with no climate or ESG angle is not relevant.",
               ["controversy", "spill", "greenwashing", "litigation"], "Controversy", scope,
               does_not_count="Routine business news with no climate or ESG angle."),
        _field("nc_category", "Kind of controversy", FieldDataType.ENUM, "The kind of controversy: climate_controversy, regulatory, litigation or other.",
               ["climate", "regulatory", "litigation"], "Controversy", scope, ["climate_controversy", "regulatory", "litigation", "other"]),
        _field("nc_severity", "Severity", FieldDataType.ENUM, "How severe the controversy is for the company: low, medium or high.",
               ["severe", "major", "fine"], "Controversy", scope, ["low", "medium", "high"]),
        _field("nc_rationale", "Why", FieldDataType.STRING, "One sentence on why the article is or is not relevant.", ["because", "reason", "article"], "Controversy", scope)]
    return DataPointSchema(
        schema_id=CONTROVERSY_ID, name="News article classification", fields=fields,
        description=f"Whether one news article about a company is a climate or ESG controversy, of what kind and how severe. {NOTE}")


def build_relevance_schema() -> DataPointSchema:
    scope = _RESULT
    fields = [
        _field("nr_relevant", "Relevant to the activity", FieldDataType.BOOLEAN,
               "Whether the search result indicates genuine recent momentum (a product launch, partnership, investment, capacity expansion or executive commentary) that "
               "specifically ties the company to the activity. Judge only from the title and snippet. Unsure means not relevant.",
               ["activity", "company", "news"], "Relevance", scope,
               does_not_count="A result where the company name and the activity words both appear by coincidence: an unrelated announcement on the same page, a directory listing, a stock-price page with no substantive content."),
        _field("nr_rationale", "Why", FieldDataType.STRING, "One sentence on why the result is or is not relevant.", ["because", "reason", "result"], "Relevance", scope)]
    return DataPointSchema(
        schema_id=RELEVANCE_ID, name="News relevance for an activity", fields=fields,
        description=f"Whether one search result is genuine news about a company's activity in a theme. {NOTE}")
