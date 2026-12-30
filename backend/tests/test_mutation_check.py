import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mutation_check.py"
spec = importlib.util.spec_from_file_location("mutation_check", SCRIPT)
mutation_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mutation_check)


@pytest.fixture
def backend_dir(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_dotted.py").write_text("import arp.net_safety\n")
    (tmp_path / "tests" / "test_from.py").write_text("from arp import net_safety, other\n")
    (tmp_path / "tests" / "test_prefix.py").write_text("import arp.net_safety_extra\n")
    (tmp_path / "tests" / "test_unrelated.py").write_text("from arp import config\n")
    monkeypatch.chdir(tmp_path)


def test_tests_for_finds_dotted_and_from_imports_only(backend_dir):
    assert mutation_check.tests_for("arp/net_safety.py") == ["tests/test_dotted.py", "tests/test_from.py"]


def test_tests_for_uses_the_test_map_instead_of_imports_when_it_has_the_module(backend_dir, monkeypatch):
    (Path("tests") / "test_via_router.py").write_text("from arp.api.main import app\n")
    monkeypatch.setattr(mutation_check, "TEST_MAP", {"arp/net_safety.py": ["tests/test_via_router.py", "tests/test_gone.py"]})
    # a test the map names but that no longer exists is dropped; the import-only tests are not added
    assert mutation_check.tests_for("arp/net_safety.py") == ["tests/test_via_router.py"]
    # not in the map: imports only
    assert mutation_check.tests_for("arp/other.py") == ["tests/test_from.py"]


def test_tests_for_a_package_init_uses_the_package_name(backend_dir):
    (Path("tests") / "test_pkg.py").write_text("from arp.portfolio import news\n")
    assert mutation_check.tests_for("arp/portfolio/__init__.py") == ["tests/test_pkg.py"]


class _Run:
    def __init__(self, returncode, stdout=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, ""


def _mutmut(monkeypatch, run_returncode, run_stdout="", seen=None):
    def run(cmd, **kwargs):
        if cmd[:2] == ["mutmut", "run"]:
            if seen is not None:
                seen["cfg"] = Path("setup.cfg").read_text()
                seen["env"] = kwargs.get("env") or {}
            return _Run(run_returncode, run_stdout)
        return _Run(0)

    monkeypatch.setattr(mutation_check.subprocess, "run", run)


def test_nothing_covered_is_reported_not_an_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _mutmut(monkeypatch, 1, "Stopping early, because we could not find any test case for any mutant.")
    assert mutation_check.mutate("arp/pkg/__init__.py", ["tests/test_x.py"]) == {"uncovered": []}


def test_a_real_mutmut_failure_is_still_an_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _mutmut(monkeypatch, 1, "failed to collect stats. runner returned 1")
    assert "error" in mutation_check.mutate("arp/x.py", ["tests/test_x.py"])


def test_mutants_copy_includes_scripts(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    seen = {}
    _mutmut(monkeypatch, 0, seen=seen)
    mutation_check.mutate("arp/x.py", ["tests/test_x.py"])
    assert "also_copy =\n    scripts/\n" in seen["cfg"]


def _main(monkeypatch, files, mutate, *options):
    monkeypatch.setattr(mutation_check, "changed_files", lambda base, since: files)
    monkeypatch.setattr(mutation_check, "tests_for", lambda path: ["tests/test_x.py"])
    monkeypatch.setattr(mutation_check, "mutate", mutate)
    monkeypatch.setattr(sys, "argv", ["mutation_check.py", "--base", "origin/main", *options])
    return mutation_check.main()


def test_uncovered_file_does_not_fail_the_job(monkeypatch, capsys):
    assert _main(monkeypatch, ["arp/pkg/__init__.py"], lambda path, tests: {"uncovered": []}) == 0
    assert "no mutant is covered by these tests" in capsys.readouterr().out


def test_config_is_skipped_not_mutated(monkeypatch, capsys):
    assert _main(monkeypatch, ["arp/config.py"], lambda path, tests: pytest.fail("mutmut ran on arp/config.py")) == 0
    assert "skipped" in capsys.readouterr().out


def test_mutants_copy_finds_the_rule_book(monkeypatch, tmp_path):
    """Tests that start the API check the rule book; mutmut's copy must get its real path, not REPO_ROOT's."""
    monkeypatch.chdir(tmp_path)
    seen = {}
    _mutmut(monkeypatch, 0, seen=seen)
    mutation_check.mutate("arp/x.py", ["tests/test_x.py"])
    assert seen["env"]["ARP_TRANSITION_BARRIER_DATA_DIR"] == str(tmp_path / "arp/transition_data/data/barrier")
    assert seen["env"]["ARP_TRANSITION_ALIGNMENT_DATA_DIR"] == str(tmp_path / "arp/transition_data/data/alignment")


def test_link_repo_root_links_missing_top_level_entries(tmp_path, monkeypatch):
    for name in ("backend/tests", "backend/scripts/check.py", "docs", "scripts/report.js", ".git"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("") if "." in path.name else path.mkdir()
    monkeypatch.chdir(tmp_path / "backend")
    made = mutation_check.link_repo_root()
    assert sorted(str(p) for p in made) == ["backend", "docs", "scripts/report.js"]
    assert Path("backend/tests").is_dir() and Path("docs").resolve() == tmp_path / "docs"
    assert Path("scripts/report.js").resolve() == tmp_path / "scripts" / "report.js"
    assert not Path(".git").exists()


def test_a_mutmut_timeout_is_reported_not_raised(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(cmd, **kwargs):
        if cmd[:2] == ["mutmut", "run"]:
            raise mutation_check.subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
        return _Run(0)

    monkeypatch.setattr(mutation_check.subprocess, "run", run)
    assert mutation_check.mutate("arp/x.py", ["tests/test_x.py"]) == {"out_of_time": []}


def test_a_timed_out_file_keeps_the_mutants_judged_until_then(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    ran = []

    def run(cmd, **kwargs):
        ran.append(cmd)
        if cmd[:2] == ["mutmut", "run"]:
            raise mutation_check.subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
        return _Run(0, "    x_f__mutmut_1: killed\n    x_f__mutmut_2: killed\n    x_f__mutmut_3: killed\n    x_f__mutmut_4: survived\n    x_f__mutmut_5: not checked\n" if "results" in cmd else "")

    monkeypatch.setattr(mutation_check.subprocess, "run", run)
    assert _main(monkeypatch, ["arp/x.py"], mutation_check.mutate) == 0
    assert "| `arp/x.py` | 1 | 3 | 1 | 75% of those judged in 10 min, 1 left |" in capsys.readouterr().out
    assert ran[1] == ["pkill", "-9", "-f", "^mutmut: |mutmut run"]  # its forks would write into the next file's database


def test_a_mutant_that_ran_too_long_does_not_make_the_file_out_of_time_and_left_out_tests_are_named(monkeypatch, capsys):
    groups = {"killed": ["a"], "timeout": ["b"], "left_out": ["tests/test_x.py::test_docs"]}
    assert _main(monkeypatch, ["arp/x.py"], lambda path, tests: groups) == 0
    assert "| 1 | 0 | 100%; without tests/test_x.py::test_docs, which fails without a mutant |" in capsys.readouterr().out


def test_a_test_that_fails_without_a_mutant_is_left_out_and_the_file_runs_again(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    configs = []

    def run(cmd, **kwargs):
        if cmd[:2] == ["mutmut", "run"]:
            configs.append(Path("setup.cfg").read_text())
            return _Run(1, "FAILED tests/test_x.py::test_docs - FileNotFoundError\n") if len(configs) == 1 else _Run(0)
        return _Run(0, "    x_f__mutmut_1: killed\n")

    monkeypatch.setattr(mutation_check.subprocess, "run", run)
    assert mutation_check.mutate("arp/x.py", ["tests/test_x.py"]) == {
        "left_out": ["tests/test_x.py::test_docs"], "killed": ["x_f__mutmut_1"]}
    assert "--deselect=tests/test_x.py::test_docs" in configs[1] and "--deselect" not in configs[0]


def test_a_timed_out_file_is_listed_and_the_next_file_still_runs(monkeypatch, capsys):
    ran = []

    def mutate(path, tests):
        ran.append(path)
        return {"out_of_time": []} if path == "arp/api/main.py" else {"killed": ["m1"]}

    assert _main(monkeypatch, ["arp/api/main.py", "arp/y.py"], mutate) == 0
    out = capsys.readouterr().out
    assert ran == ["arp/api/main.py", "arp/y.py"]
    assert "| `arp/api/main.py` | 1 | – | – | **timed out** after 10 min, before the first mutant was judged |" in out


def test_parts_split_the_changed_files_without_overlap_or_gaps():
    files = [f"arp/m{i}.py" for i in range(7)]
    parts = [mutation_check.take_part(files, f"{k}/3") for k in (1, 2, 3)]
    assert parts[0] == ["arp/m0.py", "arp/m3.py", "arp/m6.py"]
    assert sorted(sum(parts, [])) == files


def test_a_part_mutates_only_its_files(monkeypatch):
    ran = []
    assert _main(monkeypatch, ["arp/a.py", "arp/b.py", "arp/c.py"], lambda path, tests: ran.append(path) or {"killed": ["m"]}, "--part", "2/2") == 0
    assert ran == ["arp/b.py"]


def test_files_after_the_budget_are_listed_as_not_run(monkeypatch, capsys):
    clock = iter([0, 0, 7200, 7200])  # started, first file in budget, second file past it, spare
    monkeypatch.setattr(mutation_check.time, "monotonic", lambda: next(clock))
    ran = []
    assert _main(monkeypatch, ["arp/a.py", "arp/b.py"], lambda path, tests: ran.append(path) or {"killed": ["m"]}, "--budget-minutes", "60") == 0
    assert ran == ["arp/a.py"]
    assert "| `arp/b.py` | – | – | – | **not run**: the 60-minute budget is used up |" in capsys.readouterr().out
