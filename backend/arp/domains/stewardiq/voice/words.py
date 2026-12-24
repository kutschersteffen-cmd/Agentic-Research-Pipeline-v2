"""The fixed words of the VOICE rule (spec `voice-influence`, decisions 4, 5, 7, 8 and 12): requests, kinds of documents,
kinds of contacts and the names of roles and levels."""

from __future__ import annotations

from typing import Literal, NamedTuple, get_args

GoalType = Literal["Transparency", "Operational", "Strategic"]
Role = Literal["bilateral", "lead", "active", "passive"]
Level = Literal["1", "2", "3", "4A", "4B", "5"]
RequestKey = Literal[
    "publish_figure", "publish_report", "publish_method", "publish_skills_matrix", "set_target", "change_strategy", "capex_plan",
    "phase_out_date", "pay_policy", "board_or_committee", "join_initiative", "change_process", "change_site", "change_product",
    "change_supplier"]


class Request(NamedTuple):
    text: str
    goal_type: GoalType


REQUESTS: dict[RequestKey, Request] = {
    "publish_figure": Request("Publish a figure", "Transparency"),
    "publish_report": Request("Publish a report", "Transparency"),
    "publish_method": Request("Publish a method", "Transparency"),
    "publish_skills_matrix": Request("Publish a skills matrix", "Transparency"),
    "set_target": Request("Set a target", "Strategic"),
    "change_strategy": Request("Change a strategy", "Strategic"),
    "capex_plan": Request("Change the capex plan", "Strategic"),
    "phase_out_date": Request("Set a phase-out date", "Strategic"),
    "pay_policy": Request("Change the pay policy", "Strategic"),
    "board_or_committee": Request("Change the board or a committee", "Strategic"),
    "join_initiative": Request("Join an initiative", "Strategic"),
    "change_process": Request("Change a process", "Operational"),
    "change_site": Request("Change a site", "Operational"),
    "change_product": Request("Change a product", "Operational"),
    "change_supplier": Request("Change a supplier", "Operational"),
}

LEVEL_NAMES: dict[Level, str] = {
    "1": "1 No influence", "2": "2 Not demonstrable", "3": "3 Probable", "4A": "4A Very likely", "4B": "4B Very likely",
    "5": "5 Recognised"}
ROLE_NAMES: dict[Role, str] = {
    "bilateral": "Bilateral", "lead": "Lead", "active": "Active support", "passive": "Passive support"}

CompanyDocument = Literal[
    "Annual or sustainability report", "Company web page", "Press release", "Stock exchange notice", "AGM minutes",
    "Policy or charter", "Register entry"]
ObstacleDocument = Literal["Letter from the company", "Email from the company", "Meeting minutes"] | CompanyDocument
RecognitionDocument = Literal[
    "Email from the company", "Letter from the company", "Joint statement", "Annual or sustainability report", "Press release",
    "AGM transcript"]
RoleDocument = Literal["Coalition list", "Coalition letter"]
AddedValue = Literal["Benchmark", "Expert", "Method", "Argument paper", "Proposed milestones"]

ChosenType = Literal["1-on-1 Meeting", "Group / Coalition Meeting", "Board Call", "AGM Question"]
WRITTEN_TYPES = ("Formal Letter", "Email")
CONTACT_CHANNELS = (*get_args(ChosenType), *WRITTEN_TYPES)
TYPE_OF_KIND = {
    "call": "Call", "meeting": "Meeting", "shareholder_meeting": "AGM Question", "letter": "Formal Letter", "email": "Email"}

CounterpartLevel = Literal[
    "Board / Chair", "Lead Independent Director", "C-Suite / Executive", "Operational Management", "Sustainability / ESG Team",
    "Investor Relations", "Other"]
TOP_LEVELS = ("Board / Chair", "Lead Independent Director", "C-Suite / Executive")
