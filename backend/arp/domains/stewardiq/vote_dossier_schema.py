"""The schema of the ballot-item questions (spec schema-per-extraction, slice 3): one yes/no/not_found field per question of
`arp/stewardship/data/vote_dossier_questions.json`. The model reads no number here; the schema carries the meaning, `answer_question` pins the choices."""

from __future__ import annotations

from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.template_fill import NOTE
from arp.stewardship.style import load

SCHEMA_ID = "sch_ballot_questions"
ANSWERS = ("yes", "no", "not_found")
_KIND_NAMES = {
    "say_on_pay": "Say on pay", "equity_plan": "Equity plan", "merger_acquisition": "Merger or acquisition",
    "contested_director_election": "Contested director election", "shareholder_proposal_environmental": "Environmental proposal",
    "shareholder_proposal_social": "Social proposal", "shareholder_proposal_governance": "Governance proposal",
    "related_party_transaction": "Related party transaction", "share_issuance": "Share issuance"}


def build_ballot_schema() -> DataPointSchema:
    fields = []
    for kind, questions in load("vote_dossier_questions.json").items():
        group = _KIND_NAMES.get(kind, kind.replace("_", " ").capitalize())
        for q in questions:
            fields.append(FieldDefinition(
                field_id=q["id"], name=q["question"].rstrip("?"), data_type=FieldDataType.ENUM, allowed_values=list(ANSWERS),
                description=q["question"],
                extraction_instructions=(
                    f"{q['question']} Answer yes or no from the company's documents, with one verbatim quote that supports the answer. "
                    "not_found when the documents do not say. Never guess."),
                seed_keywords=list(dict.fromkeys([*q["id"].split("_"), q["id"].replace("_", " "), group.lower(), kind.replace("_", " "), "proxy statement"])),
                whose="company", group=group[:60]))
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Ballot item questions", fields=fields,
        description=f"Questions the model answers about one item on a shareholder ballot, from the company's own documents. {NOTE}")
