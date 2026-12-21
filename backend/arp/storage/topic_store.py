from __future__ import annotations

from arp.core.safe_path import safe_id
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.log_rows import LogRows
from arp.schemas.emerging_themes import EmergingThemeCandidate, LineageEvent, TopicCluster


class TopicStateStore:
    """Persistence for the Emerging Themes Scanner's period-over-period state in Postgres: one `app_documents` row
    per period and per lineage, and the candidates as the rows of log `topic_candidates`."""

    def __init__(self, dsn: str) -> None:
        self._periods_repo = JsonDocumentRepo(dsn, "topic_periods")
        self._lineage_repo = JsonDocumentRepo(dsn, "topic_lineage")
        self._candidates = LogRows(dsn, "topic_candidates")

    def save_period(self, period: str, clusters: list[TopicCluster]) -> None:
        key = safe_id(period, label="period")
        dumped = [c.model_dump(mode="json") for c in clusters]
        self._periods_repo.put(key, {"clusters": dumped})

    def load_period(self, period: str) -> list[TopicCluster] | None:
        key = safe_id(period, label="period")
        doc = self._periods_repo.get(key)
        if doc is None:
            return None
        return [TopicCluster.model_validate(row) for row in doc.get("clusters", [])]

    def list_periods(self) -> list[str]:
        return self._periods_repo.list_keys()

    def latest_period_before(self, period: str) -> str | None:
        """The most recent saved period strictly before `period`, for
        lineage linking -- periods sort lexicographically because callers
        are expected to use ISO date/week keys."""
        earlier = [p for p in self.list_periods() if p < period]
        return earlier[-1] if earlier else None

    def save_lineage_events(self, period: str, events: list[LineageEvent]) -> None:
        key = safe_id(period, label="period")
        dumped = [event.model_dump(mode="json") for event in events]
        self._lineage_repo.put(key, {"events": dumped})

    def load_lineage_events(self, period: str) -> list[LineageEvent]:
        """Used by scoring.py::compute_persistence to walk a cluster's
        GROWTH chain back through periods older than the one currently
        being scored (the current period's own events are passed in
        directly by the caller, since they haven't been saved yet at
        scoring time)."""
        doc = self._lineage_repo.get(safe_id(period, label="period")) or {}
        events = []
        for row in doc.get("events", []):
            try:
                events.append(LineageEvent.model_validate(row))
            except ValueError:  # a decodable row that is not a LineageEvent
                continue
        return events

    def load_recent_periods(self, before: str, n: int) -> list[list[TopicCluster]]:
        """The n saved periods strictly before `before`, each period's
        clusters as saved -- the trailing baseline scoring.py::compute_velocity
        uses for a BIRTH cluster with no prior self to compare against."""
        periods = sorted(p for p in self.list_periods() if p < before)[-n:]
        return [self.load_period(p) or [] for p in periods]

    def append_candidate(self, candidate: EmergingThemeCandidate) -> None:
        self._candidates.append(candidate.model_dump(mode="json"))

    def list_candidates(self) -> list[EmergingThemeCandidate]:
        candidates = []
        for row in self._candidates.rows():
            try:
                candidates.append(EmergingThemeCandidate.model_validate(row))
            except ValueError:  # a decodable row that is not a candidate
                continue
        return candidates
