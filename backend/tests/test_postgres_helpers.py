"""The clean-up between two database tests survives a thread that the last test left running."""

import threading
import time

from sqlalchemy import text

from arp.db.engine import get_engine
from arp.db.postgres_models import Base
from tests.postgres_helpers import reset_postgres_tables


def test_reset_survives_a_deadlock_with_a_leftover_writer(pg):
    tables = [t.name for t in Base.metadata.sorted_tables]
    engine = get_engine(pg)
    holds_last = threading.Event()

    def writer():
        with engine.begin() as conn:
            conn.execute(text(f"LOCK TABLE {tables[-1]} IN ROW EXCLUSIVE MODE"))
            holds_last.set()
            time.sleep(0.3)  # the reset below now holds the first table and waits for the last
            conn.execute(text(f"LOCK TABLE {tables[0]} IN ROW EXCLUSIVE MODE"))

    thread = threading.Thread(target=writer)
    thread.start()
    holds_last.wait(5)
    reset_postgres_tables(pg)
    thread.join(5)
    assert not thread.is_alive()
