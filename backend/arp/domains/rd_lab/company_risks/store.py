"""Keeps the collected risks in Postgres. A running collection writes beside the finished one and replaces it in one step at the end."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, TypeVar
from uuid import uuid4

from pydantic import BaseModel

from arp.core.errors import ClientInputError
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.company_risks.build import Collection
from arp.domains.rd_lab.company_risks.categories import KEYS, LOSSES
from arp.domains.rd_lab.company_risks.contents import (
    Choice,
    RiskDecisions,
    RiskDetail,
    RiskRun,
    RiskScope,
    RisksOverview,
    RisksWork,
    RiskTheses,
    RiskThesis,
    RiskYears,
    TariffReports,
)

NAMESPACE = "company_risks"
_ALL = (*KEYS, LOSSES.key)
Work = Literal["run", "years_run"]
T = TypeVar("T", bound=BaseModel)


class NotNow(ClientInputError):
    status_code = 409


class NotCollected(ClientInputError):
    status_code = 404


class CompanyRiskStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    # What the screens read

    def state(self) -> RisksWork:
        return RisksWork.model_validate(self._repo.get("state") or {})

    def decisions(self) -> RiskDecisions:
        return RiskDecisions.model_validate(self._repo.get("decisions") or {})

    def overview(self) -> RisksOverview:
        found = self._of_collection("overview", RisksOverview)
        names = self.decisions().names
        for category in found.categories:
            category.name = names.get(category.key, category.name)
        return found

    def risk(self, key: str) -> RiskDetail:
        return self._of_collection(f"risk:{key}", RiskDetail)

    def tariffs(self) -> TariffReports:
        return self._of_collection("tariffs", TariffReports)

    def years(self) -> RiskYears | None:
        stored = self._repo.get("years")
        return RiskYears.model_validate(stored) if stored else None

    def _of_collection(self, name: str, model: type[T]) -> T:
        collection = self.state().collection
        stored = self._repo.get(f"{collection}/{name}") if collection else None
        if stored is None:
            raise NotCollected("No risks are collected yet." if not collection else "This risk is not in the collection.")
        return model.model_validate(stored)

    # A run

    def begin(self, work: Work, by: str, scope: RiskScope | None = None) -> RisksWork:
        def edit(state: RisksWork) -> None:
            before = getattr(state, work)
            if before and before.state == "running":
                raise NotNow("ARP is already working on this.")
            setattr(state, work, RiskRun(state="running", started_by=by, started_at=datetime.now(UTC)))
            if scope and not state.collection:
                state.scope = scope

        return self._edit_state(edit)

    def reached(self, work: Work, step: str) -> None:
        self._edit_state(lambda state: _update(getattr(state, work), step=step))

    def fail(self, work: Work, error: str) -> None:
        self._edit_state(lambda state: _update(getattr(state, work), state="failed", error=error))

    def finish(self, scope: RiskScope, found: Collection) -> None:
        name = uuid4().hex[:12]
        for key, detail in found.risks.items():
            self._repo.put(f"{name}/risk:{key}", detail.model_dump(mode="json"))
        self._repo.put(f"{name}/tariffs", found.tariffs.model_dump(mode="json"))
        self._repo.put(f"{name}/overview", found.overview.model_dump(mode="json"))

        def edit(state: RisksWork) -> None:
            state.collection, state.scope, state.finished_at, state.run = name, scope, datetime.now(UTC), None
            state.losses_companies = found.overview.losses_companies

        self._edit_state(edit)
        for key in self._repo.list_keys():  # the replaced collection, and what a lost run left behind
            if "/" in key and not key.startswith((f"{name}/", "theses/")):
                self._repo.delete(key)

    def finish_years(self, years: RiskYears) -> None:
        self._repo.put("years", years.model_dump(mode="json"))
        self._edit_state(lambda state: setattr(state, "years_run", None))

    def _edit_state(self, edit: Callable[[RisksWork], None]) -> RisksWork:
        return self._edit("state", RisksWork, edit)

    # What people decide

    def rename(self, key: str, name: str) -> RiskDecisions:
        """An empty name brings the original back."""
        _known(key)

        def edit(decisions: RiskDecisions) -> None:
            decisions.names.pop(key, None)
            if name:
                decisions.names[key] = name

        return self._edit("decisions", RiskDecisions, edit)

    def decide_losses(self, choice: Literal["open", "left_out", "added"]) -> RiskDecisions:
        return self._edit("decisions", RiskDecisions, lambda decisions: setattr(decisions, "losses", choice))

    def theses(self, key: str) -> RiskTheses:
        _known(key)
        return RiskTheses.model_validate(self._repo.get(f"theses/{key}") or {})

    def all_theses(self) -> dict[str, RiskTheses]:
        return {key.removeprefix("theses/"): RiskTheses.model_validate(doc) for key, doc in self._repo.list_items() if key.startswith("theses/")}

    def begin_theses(self, key: str, by: str) -> RiskTheses:
        def edit(kept: RiskTheses) -> None:
            if kept.run and kept.run.state == "running":
                raise NotNow("ARP is already writing theses for this risk.")
            kept.run = RiskRun(state="running", started_by=by, started_at=datetime.now(UTC))

        _known(key)
        return self._edit(f"theses/{key}", RiskTheses, edit)

    def fail_theses(self, key: str, error: str) -> None:
        self._edit(f"theses/{key}", RiskTheses, lambda kept: _update(kept.run, state="failed", error=error))

    def finish_theses(self, key: str, proposed: list[RiskThesis], left_out: list[str], model: str) -> None:
        """Theses a person decided on stay; new ones replace those nobody decided on."""
        def edit(kept: RiskTheses) -> None:
            kept.theses = [t for t in kept.theses if t.choice] + proposed
            kept.left_out, kept.model, kept.run = left_out, model, None

        self._edit(f"theses/{key}", RiskTheses, edit)

    def decide_thesis(self, key: str, thesis_id: str, choice: Choice | None, by: str, folder_id: str | None = None) -> RiskTheses:
        def edit(kept: RiskTheses) -> None:
            thesis = find_thesis(kept, thesis_id)
            thesis.choice, thesis.decided_by = choice, by if choice else None
            thesis.folder_id = folder_id or thesis.folder_id

        _known(key)
        return self._edit(f"theses/{key}", RiskTheses, edit)

    def _edit(self, key: str, model: type[T], edit: Callable[[T], None]) -> T:
        def updater(stored: dict | None) -> dict:
            document = model.model_validate(stored or {})
            edit(document)
            return document.model_dump(mode="json")

        return model.model_validate(self._repo.update(key, updater))


def find_thesis(kept: RiskTheses, thesis_id: str) -> RiskThesis:
    found = next((t for t in kept.theses if t.id == thesis_id), None)
    if found is None:
        raise NotCollected("This thesis does not exist any more.")
    return found


def _known(key: str) -> None:
    if key not in _ALL:
        raise NotCollected(f"unknown risk {key}")


def _update(run: RiskRun | None, **changes: str) -> None:
    if run and run.state == "running":
        for name, value in changes.items():
            setattr(run, name, value)
