"""`scripts/compare_by_group.py`: a gain in one group of documents must not hide a loss in another."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compare_by_group

PAY, BONDS = ("sch_facts_pay", "fp_metric_weight_pct"), ("sch_facts_green_bonds", "gbf_use_amount")


def _values(n: int) -> list[int]:
    return [1_000 + 37 * i for i in range(n)]


@pytest.fixture
def folder(tmp_path):
    """Four pay and four green bond reports with 60 checked values each, ten to a page."""
    entries = []
    (tmp_path / "keys").mkdir()
    for group, (schema, field) in (("Pay", PAY), ("Green bonds", BONDS)):
        for report in (f"{field}{i}" for i in range(4)):
            entries.append({"report": report, "group": group, "schema": schema, "key": report})
            facts = [{"fact_id": f"{report}-{n}", "company_id": report, "field_id": field, "value": v, "page": n // 10, "checked_by": "test"}
                     for n, v in enumerate(_values(60))]
            (tmp_path / "keys" / f"{report}.json").write_text(json.dumps(facts))
    (tmp_path / "reports.json").write_text(json.dumps(entries))
    return tmp_path


def _run(folder: Path, name: str, read: dict[str, int], *, reports: int = 4) -> None:
    """A run that has the first `read[group]` values of each report right."""
    (folder / name).mkdir()
    for entry in json.loads((folder / "reports.json").read_text()):
        field = entry["report"][:-1]
        if int(entry["report"][-1]) < reports:
            rows = [{"field_id": field, "value": v} for v in _values(60)[: read[entry["group"]]]]
            (folder / name / f"{entry['key']}.json").write_text(json.dumps(rows))


def _compare(folder: Path, *extra: str) -> int:
    return compare_by_group.main([str(folder), "--before", "old", "--after", "new", *extra])


def test_a_gain_without_a_loss_is_taken_over(folder, capsys):
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 40})
    assert _compare(folder, "--target", "Pay") == 0
    assert "Take over: Pay gains" in capsys.readouterr().out


def test_a_gain_does_not_hide_the_loss_of_another_group(folder, capsys):
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 30})
    assert _compare(folder, "--target", "Pay") == 1
    assert "Green bonds loses 40 of 240 values" in capsys.readouterr().out


def test_a_change_for_all_groups_is_held_back_by_one_that_loses(folder):
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 30})
    _run(folder, "same", {"Pay": 30, "Green bonds": 40})
    assert _compare(folder) == 1
    assert compare_by_group.main([str(folder), "--before", "old", "--after", "same"]) == 0


def test_a_small_group_is_marked_but_cannot_block(folder, capsys):
    entries = json.loads((folder / "reports.json").read_text())
    (folder / "reports.json").write_text(json.dumps([e for e in entries if e["group"] == "Pay" or e["report"].endswith(("0", "1"))]))
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 30})
    assert _compare(folder, "--target", "Pay") == 0
    assert "Does not block, but look at: Green bonds loses 20 of 120 values" in capsys.readouterr().out


def test_many_values_of_one_table_are_one_piece_of_evidence(folder, capsys):
    """Forty gained values, but only one page in each of the four reports: four pages in a row can be luck."""
    _run(folder, "old", {"Pay": 50, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 40})
    assert _compare(folder, "--target", "Pay") == 1
    assert "Pay does not clearly gain" in capsys.readouterr().out


def test_a_report_the_old_run_lacks_is_named_and_left_out(folder, capsys):
    _run(folder, "old", {"Pay": 40, "Green bonds": 40}, reports=3)
    _run(folder, "new", {"Pay": 40, "Green bonds": 40})
    assert _compare(folder) == 0
    out = capsys.readouterr().out
    assert "Left out, not in old: fp_metric_weight_pct3, gbf_use_amount3" in out
    assert "Transition " in out and "no checked values" in out


def test_a_report_only_the_new_run_lacks_counts_as_lost(folder, capsys):
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 40})
    for i in range(4):
        (folder / "new" / f"gbf_use_amount{i}.json").unlink()
    assert _compare(folder, "--target", "Pay") == 1
    out = capsys.readouterr().out
    assert "Counted as lost, not in new: gbf_use_amount0" in out and "Green bonds loses 160 of 240 values" in out


def test_a_small_group_blocks_when_its_loss_cannot_be_luck(folder, capsys):
    entries = json.loads((folder / "reports.json").read_text())
    (folder / "reports.json").write_text(json.dumps([e for e in entries if e["group"] == "Pay" or e["report"].endswith(("0", "1"))]))
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 0})
    assert _compare(folder, "--target", "Pay") == 1
    assert "Green bonds loses 80 of 120 values" in capsys.readouterr().out


def test_a_loss_of_a_few_values_is_named(folder, capsys):
    _run(folder, "old", {"Pay": 30, "Green bonds": 41})
    _run(folder, "new", {"Pay": 60, "Green bonds": 40})
    assert _compare(folder, "--target", "Pay") == 0
    assert "look at: Green bonds loses 4 of 240 values" in capsys.readouterr().out


def test_a_wrong_value_released_without_a_person_blocks(folder, capsys):
    for entry in json.loads((folder / "reports.json").read_text()):
        key = folder / "keys" / f"{entry['key']}.json"
        key.write_text(json.dumps([*json.loads(key.read_text()), {"fact_id": "no", "company_id": entry["report"], "field_id": entry["report"][:-1],
                                                                 "value": 7, "right": False, "checked_by": "test"}]))
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 60, "Green bonds": 40})
    one = folder / "new" / "gbf_use_amount0.json"
    one.write_text(json.dumps([*json.loads(one.read_text()), {"field_id": "gbf_use_amount", "value": 7}]))
    assert _compare(folder, "--target", "Pay") == 1
    assert "Green bonds releases 1 more wrong values without a person" in capsys.readouterr().out


@pytest.mark.parametrize(("change", "message"), [({"group": "Bonds"}, "unknown group"), ({"schema": "sch_facts_cement"}, "no longer has")])
def test_checked_values_never_drop_out_silently(folder, change, message):
    _run(folder, "old", {"Pay": 30, "Green bonds": 40})
    _run(folder, "new", {"Pay": 30, "Green bonds": 40})
    entries = json.loads((folder / "reports.json").read_text())
    (folder / "reports.json").write_text(json.dumps([{**entries[0], **change}]))
    with pytest.raises(ValueError, match=message):
        _compare(folder)


def test_a_gain_of_one_content_does_not_hide_the_loss_of_another_in_the_same_group(folder, capsys):
    """Every bond report also has 60 checked impact values. The change reads more amounts and loses impact values: the group as a whole gains."""
    _run(folder, "old", {"Pay": 30, "Green bonds": 20})
    _run(folder, "new", {"Pay": 30, "Green bonds": 60})
    for report in (f"gbf_use_amount{i}" for i in range(4)):
        key = folder / "keys" / f"{report}.json"
        impact = [{**f, "fact_id": f["fact_id"] + "i", "field_id": "gbf_capacity"} for f in json.loads(key.read_text())]
        key.write_text(json.dumps([*json.loads(key.read_text()), *impact]))
        for run, read in (("old", 40), ("new", 20)):
            rows = folder / run / f"{report}.json"
            rows.write_text(json.dumps([*json.loads(rows.read_text()), *({"field_id": "gbf_capacity", "value": f["value"]} for f in impact[:read])]))
    assert _compare(folder) == 1
    assert "Do not take over: green_bonds: impact [Green bonds] loses 80 of 240 values" in capsys.readouterr().out
