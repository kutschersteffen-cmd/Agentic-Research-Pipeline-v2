"""What a person does to the VOICE record of a goal (spec `voice-influence`, decisions 7, 16 and 21): add, exclude and restore a
record, link a contact, a promise or an escalation stage, exclude and restore it. Every action stores the facts under the
version the caller saw and answers with the goal as it is afterwards."""

from __future__ import annotations

from collections.abc import Callable

from arp.db.session import transaction
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.voice import facts
from arp.domains.stewardiq.voice.facts import Facts, GoalLinkIn, StoredContact, StoredLink
from arp.domains.stewardiq.voice.goals import Goal, StoredRow, read_goals
from arp.domains.stewardiq.voice.rule import plain
from arp.domains.stewardiq.voice.views import VoiceDetail, voice_detail
from arp.schemas.common import now_iso


class VoiceDesk:
    def __init__(self, dsn: str, by: str) -> None:
        self.dsn, self.by = dsn, by

    def add_record(self, objective_id: str, record: facts.AnyRecord) -> VoiceDetail:
        def add(stored: Facts, goal: Goal) -> None:
            if record.kind == "request":
                _refuse_foreign_terms(record.terms, goal.row["description"])
            facts.add_record(stored, record, self.by)

        return self._change(objective_id, record.version, add)

    def exclude_record(self, objective_id: str, record_id: str, version: int, reason: str) -> VoiceDetail:
        return self._change(objective_id, version, lambda stored, _: facts.exclude_record(stored, record_id, reason, self.by))

    def restore_record(self, objective_id: str, record_id: str, version: int) -> VoiceDetail:
        return self._change(objective_id, version, lambda stored, _: facts.restore_record(stored, record_id))

    def set_link(self, objective_id: str, link_id: str, body: GoalLinkIn) -> VoiceDetail:
        def link(stored: Facts, goal: Goal) -> None:
            row, by_itself = _row(goal, link_id), _is_linked_by_itself(goal, link_id)
            if not body.linked:
                if by_itself:
                    raise DeskError(422, "Exclude it instead.")
                if link_id not in stored.links:
                    raise DeskError(422, "This is not linked to the goal.")
                if stored.is_excluded(link_id):
                    raise DeskError(409, "Use it again before you unlink it.")
                del stored.links[link_id]
                if contact := stored.contacts.get(link_id.partition(":")[2]):
                    contact.type = None  # so that a wrong kind can be chosen anew
                return
            self._store_details(stored, row, body)
            if not by_itself:
                before = stored.links.get(link_id)
                stored.links[link_id] = StoredLink(linked=True, by=self.by, at=now_iso(), excluded=before and before.excluded)

        return self._change(objective_id, body.version, link)

    def exclude_link(self, objective_id: str, link_id: str, version: int, reason: str) -> VoiceDetail:
        def exclude(stored: Facts, goal: Goal) -> None:
            _row(goal, link_id)
            if link_id not in {r.id for r in goal.rows.linked}:
                raise DeskError(422, "This is not linked to the goal.")
            facts.exclude_link(stored, link_id, reason, self.by)

        return self._change(objective_id, version, exclude)

    def restore_link(self, objective_id: str, link_id: str, version: int) -> VoiceDetail:
        def restore(stored: Facts, goal: Goal) -> None:
            _row(goal, link_id)
            facts.restore_link(stored, link_id)

        return self._change(objective_id, version, restore)

    def _store_details(self, stored: Facts, row: StoredRow, body: GoalLinkIn) -> None:
        details = body.details()
        if row.shown.kind != "contact":
            if any(v is not None for v in details.values()):
                raise DeskError(422, "Only a contact has a kind and details.")
            return
        activity_id = row.shown.id.partition(":")[2]
        before = stored.contacts.get(activity_id)
        if row.type_is_stored:
            if body.type:
                raise DeskError(422, "The kind of this contact is on record.")
        elif not (body.type or (before and before.type)):
            raise DeskError(422, "Choose the kind of contact.")
        if details:
            kept = before.model_dump(exclude={"by", "at"}) if before else {}
            cleared = {*kept.pop("cleared", []), *details} - {name for name, value in details.items() if value is not None}
            stored.contacts[activity_id] = StoredContact(**{**kept, **details}, cleared=sorted(cleared), by=self.by, at=now_iso())

    def _change(self, objective_id: str, version: int, apply: Callable[[Facts, Goal], None]) -> VoiceDetail:
        with transaction(self.dsn) as session:
            goal = next(iter(read_goals(session, objective_id)), None)
            if goal is None:
                raise DeskError(404, "Goal not found")
            facts.change_facts(session, self.dsn, objective_id, version, lambda stored: apply(stored, goal))
            session.flush()
            return voice_detail(session, objective_id)


def _row(goal: Goal, link_id: str) -> StoredRow:
    row = goal.find(link_id)
    if row is None:
        raise DeskError(404, "Record not found")
    if row.objective_id not in (None, goal.row["objective_id"]):
        raise DeskError(422, "This belongs to another goal.")
    if row.shown.why_not:
        raise DeskError(422, row.shown.why_not)
    return row


def _is_linked_by_itself(goal: Goal, link_id: str) -> bool:
    return any(r.id == link_id and r.by_itself for r in goal.rows.linked)


def _refuse_foreign_terms(terms: list[str], description: str | None) -> None:
    if any(plain(t) not in plain(description or "") for t in terms):
        raise DeskError(422, "This term is not in the goal.")
