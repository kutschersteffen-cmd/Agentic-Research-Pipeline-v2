"""An argument the read does not have goes back to the model: dropped, "companies" would rank every company (spec agent-layer-parity)."""
from arp.agent.router import TurnRouting, run_read
from arp.core.auth import Principal

WHO = Principal(user_id="u", name="u", role="analyst")


def test_an_argument_the_read_does_not_have_is_sent_back():
    args = {"companies": ["Intel"], "columns": [{"metric": "Net income"}]}
    out = run_read(TurnRouting(route="read", capability="query_companies", args=args, standalone_question="q", reason="r"), {}, "accepted", WHO)
    assert out["status"] == "failed" and out["retry"]
    assert out["error"].startswith("query_companies has no argument companies; it has ") and "company_ids" in out["error"]
