"""What each kind of report asks for (spec `engagement-desk`, slice 8): its sections with their questions. The UK Stewardship
Code groups them (spec `uk-stewardship-report`): there a section has parts, and each part a rhythm that ARP proposes."""

from __future__ import annotations

from typing import Literal, NamedTuple

Kind = Literal["client", "uk_code", "icswg", "annual", "voice"]
Rhythm = Literal["yearly", "on_change"]


class SectionKind(NamedTuple):
    key: str
    title: str
    question: str  # asked while the section has no text
    follows_record: bool = False  # filled from the record until a person writes something else
    rhythm: Rhythm = "yearly"
    by_person: bool = False  # no document knows it: ARP never drafts it


class CodeSection(NamedTuple):
    key: str
    title: str
    short: str
    parts: tuple[SectionKind, ...]


_SUMMARY = SectionKind("summary", "What we did", "What did we do in the year?", True)
_FOCUS = SectionKind("focus", "What we focused on", "What did we focus on?", True)
_NOT_SUCCEEDED = SectionKind("not_succeeded", "Where we did not succeed", "Which goals did we miss, and why?")
_NEXT = SectionKind("next", "What comes next", "Which steps and promises are open?")

UK_CODE = (
    CodeSection("intro", "Introduction", "Introduction", (
        SectionKind("glance", "The year at a glance", "What did the year look like in figures?", True),
        SectionKind("assets", "Assets under management", "How much do we manage, split by asset class, region and type of client?", by_person=True),
        SectionKind("ai_use", "How AI was used", "How was AI used in stewardship and for this report?", True))),
    CodeSection("a", "A: Organisation, beliefs and approach", "A Organisation", (
        SectionKind("approach", "Approach and beliefs", "What is our purpose, what do we believe, and what is stewardship for us?", rhythm="on_change"),
        SectionKind("clients", "Clients", "Who are our clients, and over what time do they invest?", rhythm="on_change"))),
    CodeSection("b", "B: Governance and resources", "B Governance", (
        SectionKind("responsible", "Who is responsible", "Who oversees stewardship, and who decides?", rhythm="on_change"),
        SectionKind("people", "People and systems", "Which people, systems and incentives does stewardship have?", rhythm="on_change"))),
    CodeSection("c", "C: Policies, processes and review", "C Policies", (
        SectionKind("policies", "Policies and their review", "Which policies apply, and how are they reviewed?", rhythm="on_change"),
        SectionKind("escalation", "Escalation", "What do we do when engagement does not succeed?", rhythm="on_change"))),
    CodeSection("d", "D: Conflicts of interest", "D Conflicts", (
        SectionKind("conflicts", "How conflicts are managed", "How do we find and manage conflicts of interest?", rhythm="on_change"),
        SectionKind("conflict_case", "Example of the year", "Which conflict came up in the year, and how was it handled?"))),
    CodeSection("e", "E: Dialogue with clients", "E Clients", (
        SectionKind("client_information", "How clients are informed", "What do clients get to see, and how often?", rhythm="on_change"),
        SectionKind("client_views", "What clients asked for", "What did clients ask for in the year, and what followed?"))),
    CodeSection("p1", "Principle 1: Stewardship and investment", "1 Investment", (
        SectionKind("principle_1", "How themes are chosen", "How are the themes of stewardship chosen and used in investment decisions?", rhythm="on_change"),
        SectionKind("investment_decision", "Example of an investment decision", "Which investment decision of the year did stewardship change?"))),
    CodeSection("p2", "Principle 2: Market-wide and systemic risks", "2 Market-wide risks", (
        SectionKind("principle_2", "Position on these risks", "How do we identify and respond to these risks?", rhythm="on_change"),
        SectionKind("initiatives", "Work with policy makers and initiatives", "With whom did we work on these risks in the year, and what came of it?"))),
    CodeSection("p3", "Principle 3: Engagement", "3 Engagement", (
        SectionKind("engagement_process", "How companies and topics are chosen", "How do we choose the companies and topics?", rhythm="on_change"),
        SectionKind("principle_3", "The year in numbers", "How did we engage?", True))),
    CodeSection("p4", "Principle 4: Rights and responsibilities", "4 Voting rights", (
        SectionKind("principle_4", "How we voted", "How did we use our votes?", True),
        SectionKind("no_vote", "When we do not vote", "When do we not vote, and what about lent shares?", rhythm="on_change"),
        SectionKind("eligible", "Share of all possible votes", "On how many items could we have voted in the year?", True),
        SectionKind("key_votes", "Results of the key votes", "Which votes mattered most, how did we vote, and how did they end?", by_person=True))),
    CodeSection("p5", "Principle 5: External managers", "5 External managers", (
        SectionKind("principle_5", "Use of external managers", "How do we choose and oversee external managers?", rhythm="on_change"),)),
    CodeSection("p6", "Principle 6: Service providers", "6 Service providers", (
        SectionKind("principle_6", "Use of service providers", "Which service providers do we use, and what for?", rhythm="on_change"),
        SectionKind("provider_quality", "How their quality was checked", "How was the quality of the providers checked in the year, and what was found?"))),
)

# What the Financial Reporting Council expects of a report under the Code, and the parts that answer it.
UK_CODE_ASKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Purpose, beliefs, clients and assets are described", ("approach", "clients", "assets")),
    ("Governance and resources are described", ("responsible", "people")),
    ("Policies and their review are described", ("policies",)),
    ("Conflicts are explained with an example", ("conflicts", "conflict_case")),
    ("Clients' views and what followed are shown", ("client_information", "client_views")),
    ("Stewardship and investment decisions are linked by an example", ("principle_1", "investment_decision")),
    ("Market-wide risks and joint work are covered", ("principle_2", "initiatives")),
    ("Engagement shows results and what follows after no success", ("principle_3", "escalation")),
    ("Votes are given with their share of all possible votes and the results of key votes", ("principle_4", "eligible", "key_votes")),
    ("The use of AI and the quality of providers are explained", ("ai_use", "provider_quality")),
)

SECTIONS: dict[Kind, tuple[SectionKind, ...]] = {
    "client": (_SUMMARY, _FOCUS, _NOT_SUCCEEDED, _NEXT),
    "annual": (_SUMMARY, _FOCUS, _NOT_SUCCEEDED, _NEXT),
    "icswg": (),
    "voice": (),
    "uk_code": tuple(part for section in UK_CODE for part in section.parts),
}
BEFORE_PARTS = {  # the titles of the reports under the UK Code that were sent before it had parts
    "principle_1": "Principle 1: Stewardship and investment", "principle_2": "Principle 2: Market-wide and systemic risks",
    "principle_3": "Principle 3: Engagement", "principle_4": "Principle 4: Rights and responsibilities",
    "principle_5": "Principle 5: External managers", "principle_6": "Principle 6: Service providers",
}
