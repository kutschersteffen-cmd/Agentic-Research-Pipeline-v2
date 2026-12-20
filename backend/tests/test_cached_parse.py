"""cached_parse: a parse that fell back to pypdf is stored under the pypdf version, never under docling's (B2-B06)."""

from pathlib import Path

from arp.ingestion import local_files


class _Store:
    def __init__(self):
        self.stored = {}

    def get_or_parse(self, path, *, parser_version, parse):
        if parser_version not in self.stored:
            self.stored[parser_version] = parse(path)
        return self.stored[parser_version]


def test_a_parse_that_fell_back_to_plain_text_is_stored_under_the_plain_version(monkeypatch):
    versions = iter(["docling", "pypdf", "pypdf"])  # before the parse, after it (docling failed), for the second store call
    monkeypatch.setattr(local_files, "parser_version", lambda settings=None: next(versions))
    store = _Store()
    assert local_files.cached_parse(store, Path("x.pdf"), lambda p: ("plain text", [0], [])) == ("plain text", [0], [])
    assert list(store.stored) == ["pypdf"]


def test_a_parse_that_kept_its_version_is_stored_under_it(monkeypatch):
    monkeypatch.setattr(local_files, "parser_version", lambda settings=None: "docling")
    store = _Store()
    local_files.cached_parse(store, Path("x.pdf"), lambda p: ("tables", [0], []))
    assert list(store.stored) == ["docling"]
