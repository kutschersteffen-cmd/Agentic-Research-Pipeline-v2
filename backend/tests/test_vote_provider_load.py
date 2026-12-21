"""Audit B2-G07: the provider loader keys rows by provider and file, and a corrected file replaces the old rows."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from arp.db.postgres_models import VoteItemModel, VoteMeetingModel, VoteProviderRecommendationModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_provider
from arp.domains.stewardiq.vote_season import compared_value

HEADER = "provider,isin,meeting_date,proposal_text,recommendation\n"


def _write(tmp_path, name: str, provider: str, rec: str):
    path = tmp_path / name
    path.write_text(HEADER + f"{provider},US0000000001,2025-05-14,Elect Jane Doe,{rec}\n")
    return path


def _stored(pg):
    with transaction(pg) as s:
        return sorted(
            (r.provider, r.file, r.recommendation, r.status) for r in s.scalars(select(VoteProviderRecommendationModel))
        )


def test_two_providers_with_the_same_file_name_keep_their_own_rows(pg, tmp_path):
    with transaction(pg) as s:
        s.add(VoteMeetingModel(meeting_id="M1", source="t", external_id="M1", isin="US0000000001", meeting_date=datetime(2025, 5, 14, tzinfo=UTC)))
        s.flush()
        s.add(VoteItemModel(item_id="M1-1", source="t", external_id="M1-1", meeting_id="M1", item_number="1", description="Elect Jane Doe"))
    (tmp_path / "iss").mkdir()
    (tmp_path / "gl").mkdir()
    vote_provider.load_provider(_write(tmp_path / "iss", "recs_2025.csv", "ISS", "For"), pg)
    vote_provider.load_provider(_write(tmp_path / "gl", "recs_2025.csv", "GL", "Against"), pg)
    assert _stored(pg) == [("GL", "GL/recs_2025.csv", "against", "accepted"), ("ISS", "ISS/recs_2025.csv", "for", "accepted")]

    # a corrected file under a new name replaces that provider's earlier row for the meeting: no second version
    vote_provider.load_provider(_write(tmp_path / "gl", "recs_2025_v2.csv", "GL", "For"), pg)
    stored = _stored(pg)
    assert [r for r in stored if r[0] == "GL"] == [("GL", "GL/recs_2025_v2.csv", "for", "accepted")]
    assert compared_value([r[2] for r in stored if r[0] == "GL"]) == "for"
