"""What a task file must look like (spec task-files, decision 1)."""
from __future__ import annotations

import pytest

from arp.orchestration.task_files import BadTaskFile, parse
from tests.task_fixtures import FILE, FILE_STEPS

NAME, STEPS = "The file needs a name", "The file needs a heading"


def test_the_name_and_the_steps_are_read():
    assert parse(FILE) == ("Collect climate data", FILE_STEPS)


def test_a_german_heading_of_any_level_and_windows_line_ends_are_read():
    assert parse(FILE.replace("## Steps", "### schritte").replace("\n", "\r\n"))[1] == FILE_STEPS


def test_an_indented_list_belongs_to_the_step_above_it():  # AC-7
    steps = parse(FILE.replace("project.\n", "project.\n   1. Check the year.\n"))[1]
    assert len(steps) == 4 and len(steps[0].splitlines()) == 2 and steps[0].endswith("1. Check the year.")


def test_lines_in_a_code_block_are_neither_headings_nor_steps():
    text = FILE.replace("# Collect", "```\n# Not the name\n```\n# Collect").replace("2. Decide", "```sh\n# a comment\n7. echo\n```\n2. Decide")
    name, steps = parse(text)
    assert name == "Collect climate data" and len(steps) == 4 and "7. echo" in steps[0]


def test_the_list_ends_at_the_next_heading():
    assert parse(FILE + "\n### Yardstick\n\n1. Nothing wrong.\n")[1] == FILE_STEPS


@pytest.mark.parametrize(("text", "message"), [
    ("", "The file is empty."),
    (FILE + "x" * (20_001 - len(FILE)), "The file is longer than 20,000 characters."),
    (FILE.replace("# Collect climate data\n", "", 1), NAME),
    (FILE.replace("Collect climate data", "x" * 121), NAME),
    (FILE.replace("## Steps", "## What to do"), STEPS),
    (FILE.replace("## Steps", "# Steps"), STEPS),
    (FILE.replace("## Steps", "## Steps and more"), STEPS),
    (FILE.replace("3. List", "4. List"), STEPS),
    (FILE.replace("4. Ask colleagues for what is missing.", "4."), STEPS),
    ("# T\n## Steps\n" + "\n".join(f"{n}. s" for n in range(1, 32)), STEPS),
])
def test_a_file_that_breaks_a_rule_is_refused_with_its_message(text, message):
    with pytest.raises(BadTaskFile, match=message):
        parse(text)


def test_the_limits_themselves_are_allowed():
    assert parse(FILE + "x" * (20_000 - len(FILE))) and parse(FILE.replace("Collect climate data", "x" * 120))
    assert len(parse("# T\n## Steps\n" + "\n".join(f"{n}. s" for n in range(1, 31)))[1]) == 30
