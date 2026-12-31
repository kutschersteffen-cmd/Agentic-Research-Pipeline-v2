"""Spec schema-per-extraction, slice 1: question lines, the check levels on a reader's answers, and the second call (AC-41 to AC-46)."""

from arp.checks.field_rules import rule_level, schema_rules
from arp.checks.schema_answers import Row, check_answers, question_lines, read_checked
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.rules import FormulaRule


def _f(field_id, data_type=FieldDataType.NUMBER, **kw) -> FieldDefinition:
    kw.setdefault("extraction_instructions", f"Read {field_id}.")
    return FieldDefinition(field_id=field_id, name=field_id.upper(), description="d", data_type=data_type, **kw)


def _schema() -> DataPointSchema:
    note = FormulaRule(rule_id="r1", kind="formula", test={"left": {"field": "c"}, "op": "<=", "right": {"value": 2}}, if_broken="note")
    return DataPointSchema(schema_id="t", name="t", fields=[
        _f("a", check_config=CheckConfig(max_value=100, non_negative=True)),
        _f("b", check_config=CheckConfig(le_of=["a"])),
        _f("c", check_config=CheckConfig(prior_change_max=0.5), rules=[note]),
        _f("d", FieldDataType.ENUM, allowed_values=["x", "y"]),
        _f("e")])


def test_ac41_question_lines_carry_the_meaning_of_the_fields():
    plain = _f("p")
    meant = _f("m", extraction_instructions="Y1", whose="part", part="one segment", value_kind="target", measured_against="total revenue", does_not_count="X1")
    text = question_lines(DataPointSchema(schema_id="t", name="t", fields=[plain, meant]), ["m"])
    assert all(word in text for word in ("m", "Y1", "one segment", "target", "total revenue", "X1")) and "p (" not in text
    assert question_lines(DataPointSchema(schema_id="t", name="t", fields=[plain])) == "- p (P): Read p."


def test_ac42_the_broken_rules_by_level():
    schema = _schema()
    row = Row("r1", {"a": 120, "b": 130, "c": 3.0, "d": "z", "e": "abc"})
    found = check_answers(schema, [row], {"r1": {"c": 1.0}})
    assert [(x.row, x.field_id, x.rule, x.level) for x in found] == [
        ("r1", "a", "range", 1), ("r1", "b", "le_of:a", 2), ("r1", "c", "rule:r1", 3), ("r1", "c", "prior_change_max", 3),
        ("r1", "d", "allowed_values", 1), ("r1", "e", "data_type", 1)]
    said = {(r.field_id, r.key): r.sentence for r in schema_rules(schema)}
    assert [x.sentence for x in found[:3]] == [said["a", "range"], said["b", "le_of:a"], said["c", "rule:r1"]]
    by_id = {f.field_id: f for f in schema.fields}
    assert [rule_level(x.rule, by_id[x.field_id]) for x in found] == [x.level for x in found]


def _asker(*answers):
    calls = []

    async def ask(sentences):
        calls.append(sentences)
        return answers[min(len(calls), len(answers)) - 1]
    return ask, calls


async def test_ac43_a_second_call_fixes_the_answer():
    ask, calls = _asker([Row("r1", {"a": 120})], [Row("r1", {"a": 80})])
    result = await read_checked(_schema(), ask)
    assert len(calls) == 2 and calls[0] == [] and len(calls[1]) == 1 and calls[1][0].startswith("r1: ")
    assert (result.asked_again, result.review, [x for x in result.findings if x.level == 1]) == (True, [], [])


async def test_ac44_a_second_broken_answer_is_asked_no_third_time():
    ask, calls = _asker([Row("r1", {"a": 120})], [Row("r1", {"a": 120})])
    result = await read_checked(_schema(), ask)
    assert len(calls) == 2 and result.review == [("r1", "a")]


async def test_ac45_a_level_3_finding_is_a_note_only():
    ask, calls = _asker([Row("r1", {"c": 3.0})])
    result = await read_checked(_schema(), ask)
    assert len(calls) == 1 and not result.asked_again and result.review == [] and [x.level for x in result.findings] == [3]


async def test_ac46_only_the_broken_row_is_named_in_the_second_call():
    ask, calls = _asker([Row("r1", {"a": 80}), Row("r2", {"a": 120})], [Row("r1", {"a": 80}), Row("r2", {"a": 90})])
    result = await read_checked(_schema(), ask)
    assert len(calls[1]) == 1 and calls[1][0].startswith("r2: ") and result.review == []
