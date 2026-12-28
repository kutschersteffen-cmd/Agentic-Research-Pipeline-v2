"""The Engagement Desk (spec `engagement-desk`, slice 4): Standards (guidelines, expectations, themes) and Settings. Reading
needs a viewer and changing an analyst, through the router-level `authorize`; what says which companies are held needs
`holdings_reader`, and only an approver changes who reads reports."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.api.routers.engagement_desk import DeskUser
from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq.desk import expectation_results as results
from arp.domains.stewardiq.desk.desk_settings import DeskSettings, change_settings, desk_settings
from arp.domains.stewardiq.desk.expectations import (
    CompanyCheckIn,
    ExpectationIn,
    Expectations,
    ExpectationVersion,
    FactRule,
    OptionalText,
    StoredExpectation,
    Text,
)
from arp.domains.stewardiq.desk.lists import EngagementLists, this_year
from arp.domains.stewardiq.desk.theme_texts import Pillar, ThemeText, change_theme, theme_texts
from arp.domains.stewardiq.desk.themes import ThemeId
from arp.domains.stewardiq.desk.voting_guidelines import HousePolicy, VotingGuideline, voting_guidelines

router = APIRouter(prefix="/api/engagement/desk", tags=["engagement"])
ONE = "/expectations/{expectation_id}"


class ExpectationOut(ExpectationIn):
    id: str
    checked_with: str | None  # the label of the fact, `Checked by a person`, or null while it is not linked
    not_met: int | None
    with_value: int | None  # held companies whose result is known
    version: int
    versions: list[ExpectationVersion]


class GuidelinesOut(BaseModel):
    policy: HousePolicy
    held: int | None  # companies we hold
    voting: list[VotingGuideline]
    expectations: list[ExpectationOut]


class EditExpectation(ExpectationIn):
    version: int
    what_changed: OptionalText = None


class VersionSeen(BaseModel):
    version: int


class TryIn(BaseModel):
    rule: FactRule
    sectors: list[Text] = []


class ThemeOut(ThemeText):
    id: str
    guidelines: int  # voting guidelines and expectations
    companies: int  # on this year's list


class ThemesOut(BaseModel):
    version: int
    themes: list[ThemeOut]


class EditTheme(BaseModel):
    name: Text
    covers: Text
    pillar: Pillar | None
    version: int


class Standards:
    """What a signed-in user reads and changes under Standards."""

    def __init__(self, user: DeskUser = Depends()) -> None:
        self.user = user
        self.expectations = Expectations(user.dsn)

    def guidelines(self) -> GuidelinesOut:
        stored, held = self.expectations.all(), self.user.held()
        with transaction(self.user.dsn) as session:
            policy, voting = voting_guidelines(session, self.user.dsn, list(held.companies) if held else None)
            expectations = _all_shown(session, stored, held)
        return GuidelinesOut(policy=policy, held=len(held.companies) if held else None, voting=voting, expectations=expectations)

    def one(self, expectation_id: str) -> ExpectationOut:
        stored = next(e for e in self.expectations.all() if e.id == expectation_id)
        with transaction(self.user.dsn) as session:
            return _all_shown(session, [stored], self.user.held())[0]

    def checked(self, new: ExpectationIn) -> ExpectationIn:
        with transaction(self.user.dsn) as session:
            return new.model_copy(update={"rule": results.checked_rule(session, new.rule)})


def _all_shown(session: Session, stored: list[StoredExpectation], held: HeldOn | None) -> list[ExpectationOut]:
    labels = {f.fact: f.label for f in results.facts(session)} if any(e.rule for e in stored) else {}
    companies = results.HeldCompanies(session, held, [e.rule for e in stored]) if held else None
    return [_shown(e, labels, companies.counts(e) if companies else results.Counts()) for e in stored]


def _shown(e: StoredExpectation, labels: dict[str, str], counts: results.Counts) -> ExpectationOut:
    return ExpectationOut(**e.model_dump(exclude={"checks", "asked_since", "removed"}), version=e.version, checked_with=results.checked_with(e, labels),
                          not_met=counts.not_met, with_value=counts.with_value)


@router.get("/guidelines")
def get_guidelines(standards: Standards = Depends()) -> GuidelinesOut:
    return standards.guidelines()


@router.get("/facts")
def list_facts(user: DeskUser = Depends()) -> list[results.FactOut]:
    with transaction(user.dsn) as session:
        return results.facts(session)


@router.post("/expectations", status_code=201)
def add_expectation(body: ExpectationIn, standards: Standards = Depends()) -> ExpectationOut:
    return standards.one(standards.expectations.add(standards.checked(body), standards.user.name).id)


@router.post("/expectations/try")
def try_expectation(body: TryIn, user: DeskUser = Depends()) -> results.Tried:
    """What a rule would say about the companies we hold; nothing is stored."""
    held = user.held()
    with transaction(user.dsn) as session:
        return results.try_rule(session, body.rule, body.sectors, held)


@router.put(ONE)
def edit_expectation(expectation_id: str, body: EditExpectation, standards: Standards = Depends()) -> ExpectationOut:
    standards.expectations.get(expectation_id)  # an unknown one is a 404 before its rule is looked at
    new = standards.checked(ExpectationIn(**body.model_dump(exclude={"version", "what_changed"})))
    standards.expectations.edit(expectation_id, new, body.version, by=standards.user.name, what_changed=body.what_changed)
    return standards.one(expectation_id)


@router.post(f"{ONE}/remove", status_code=204)
def remove_expectation(expectation_id: str, body: VersionSeen, standards: Standards = Depends()) -> None:
    standards.expectations.remove(expectation_id, body.version)


@router.post(f"{ONE}/checks", status_code=201)
def record_check(expectation_id: str, body: CompanyCheckIn, standards: Standards = Depends()) -> ExpectationOut:
    expectation = standards.expectations.get(expectation_id)
    with transaction(standards.user.dsn) as session:
        results.refuse_known_value(session, expectation, body.company_uuid)
    standards.expectations.record_check(expectation_id, body, standards.user.name)
    return standards.one(expectation_id)


@router.get(f"{ONE}/companies")
def list_companies(expectation_id: str, standards: Standards = Depends()) -> list[results.CompanyOut]:
    expectation, held = standards.expectations.get(expectation_id), standards.user.held()
    if held is None:
        raise HTTPException(403, "Requires role 'holdings_reader'")
    with transaction(standards.user.dsn) as session:
        return results.companies_of(session, expectation, held)


@router.get("/themes")
def get_themes(user: DeskUser = Depends()) -> ThemesOut:
    expectations = Expectations(user.dsn).all()
    listed = Counter(t for entry in EngagementLists(user.dsn).get(this_year()).entries for t in entry.themes)
    with transaction(user.dsn) as session:
        texts = theme_texts(session)
        _, voting = voting_guidelines(session, user.dsn, None)
    guidelines = Counter(g.theme_id for g in (*voting, *expectations))
    return ThemesOut(version=texts.version, themes=[
        ThemeOut(id=t, **text.model_dump(), guidelines=guidelines[t], companies=listed[t]) for t, text in texts.themes.items()])


@router.put("/themes/{theme_id}")
def edit_theme(theme_id: ThemeId, body: EditTheme, user: DeskUser = Depends()) -> ThemesOut:
    change_theme(user.dsn, theme_id, ThemeText(**body.model_dump(exclude={"version"})), body.version)
    return get_themes(user)


@router.get("/settings")
def get_settings_of_the_desk(user: DeskUser = Depends()) -> DeskSettings:
    with transaction(user.dsn) as session:
        return desk_settings(session)


@router.put("/settings")
def put_settings(body: DeskSettings, user: DeskUser = Depends()) -> DeskSettings:
    return change_settings(user.dsn, body, user.may_approve)
