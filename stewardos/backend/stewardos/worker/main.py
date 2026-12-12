"""Standalone StewardOS worker (advisory-locked on Postgres; never runs inside FastAPI lifespan).

Checks for stalled engagements (>180 days inactive) and upcoming T-21 proxy ballots to
ensure House Policy recommendations are evaluated and staged for human review.
"""

from __future__ import annotations

from sqlalchemy import select, text

from stewardos.domains.engagement.public import flag_stalled_engagements
from stewardos.domains.proxy_beacon.public import evaluate_resolution_policy
from stewardos.platform.db.models import ProxyResolution
from stewardos.runtime.container import wire

ADVISORY_LOCK_KEY = 918273645


def run_once(database_url: str | None = None) -> dict[str, int]:
    ctr = wire(database_url=database_url, auto_create_and_seed=True)
    evaluated = 0
    stalled_flagged = 0

    with ctr.session_factory() as session:
        dialect = session.bind.dialect.name if session.bind is not None else ""
        if dialect == "postgresql":
            locked = session.execute(
                text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK_KEY}
            ).scalar()
            if not locked:
                return {"evaluated_resolutions": 0, "stalled_engagements_flagged": 0}

        try:
            stalled_flagged = flag_stalled_engagements(session, idle_days=180)

            for res in session.scalars(select(ProxyResolution)).all():
                evaluate_resolution_policy(session, res.id)
                evaluated += 1

            session.commit()
        finally:
            if dialect == "postgresql":
                session.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})

    return {"evaluated_resolutions": evaluated, "stalled_engagements_flagged": stalled_flagged}


if __name__ == "__main__":
    summary = run_once()
    print(f"StewardOS worker cycle complete: {summary}")
