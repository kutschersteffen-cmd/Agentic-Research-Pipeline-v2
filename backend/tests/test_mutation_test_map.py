import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mutation_test_map.py"
spec = importlib.util.spec_from_file_location("mutation_test_map", SCRIPT)
mutation_test_map = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mutation_test_map)


def test_module_of_keeps_the_path_from_arp_and_drops_everything_else():
    assert mutation_test_map.module_of("/home/runner/work/r/r/backend/arp/domains/x/y.py") == "arp/domains/x/y.py"
    assert mutation_test_map.module_of("/home/runner/work/r/r/backend/tests/test_a.py") is None
    assert mutation_test_map.module_of("/usr/lib/python3/site-packages/arp.txt") is None


def test_tests_of_names_test_files_and_ignores_import_time():
    contexts = ["", "tests/test_a.py::test_one|run", "tests/test_a.py::test_two|setup", "tests/e2e/test_b.py::test_c[x]|run"]
    assert mutation_test_map.tests_of(contexts) == {"tests/test_a.py", "tests/e2e/test_b.py"}


def test_build_maps_a_module_to_the_test_files_that_ran_its_lines(tmp_path):
    from coverage import CoverageData

    db = tmp_path / "cov.db"
    data = CoverageData(basename=str(db))
    for context, path, lines in [
        ("tests/test_a.py::test_one|run", "/w/backend/arp/x.py", [1, 2]),
        ("tests/test_b.py::test_two|run", "/w/backend/arp/x.py", [2]),
        ("tests/test_b.py::test_two|run", "/w/backend/arp/y.py", [5]),
        ("", "/w/backend/arp/z.py", [1]),  # only run at import
    ]:
        data.set_context(context)
        data.add_lines({path: lines})
    data.write()
    assert mutation_test_map.build([str(db)]) == {"arp/x.py": ["tests/test_a.py", "tests/test_b.py"], "arp/y.py": ["tests/test_b.py"]}
