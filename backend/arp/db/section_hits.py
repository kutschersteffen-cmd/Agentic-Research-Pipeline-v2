"""Section-map learning (spec central-evidence-pipeline, slice 6): a confirmed value remembers the kind of section
(`role`) its citation sat in, so the next company's search for the same field looks in such sections first."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import ValueCitation
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel, SectionHitModel


def learn_sections(session: Session, observation_id: int, field_id: str) -> None:
    """One `section_hits` row for each citation of the observation that starts inside an indexed section of its document.
    Called when the observation's value becomes an accepted fact; a second call for the same observation adds nothing."""
    s, c = DocumentSectionModel, DocumentChunkModel
    cited = session.scalars(select(ValueCitation).where(
        ValueCitation.observation_id == observation_id, ValueCitation.char_start.is_not(None)))
    for cite in cited:
        # a re-indexed document has sections of two parser versions: the newest one counts
        found = session.execute(
            select(s.section_id, s.role, c.doc_type).join(c, c.section_id == s.section_id)
            .where(c.doc_id == cite.doc_id, s.char_start <= cite.char_start, cite.char_start < s.char_end)
            .order_by(s.parser_version.desc()).limit(1)).first()
        if found is None:
            continue
        section_id, role, doc_type = found
        already = session.scalar(select(SectionHitModel.hit_id).where(
            SectionHitModel.observation_id == observation_id, SectionHitModel.section_id == section_id).limit(1))
        if already is None:
            session.add(SectionHitModel(field_id=field_id, doc_type=doc_type, role=role, doc_id=cite.doc_id,
                                        section_id=section_id, observation_id=observation_id))
