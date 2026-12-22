import tempfile
from pathlib import Path

import pytest
from fastapi import BackgroundTasks

from arp.api.routers.stewardship_reporting import _deck_response


def test_deck_response_removes_its_temp_dir_when_the_build_fails(monkeypatch):
    made: list[Path] = []
    real = tempfile.mkdtemp
    monkeypatch.setattr(tempfile, "mkdtemp", lambda **kw: made.append(Path(real(**kw))) or made[-1])

    def build(data, path, pdf=False):
        raise ValueError("deck failed")

    with pytest.raises(ValueError, match="deck failed"):
        _deck_response(build, None, "x.pptx", BackgroundTasks())
    assert made and not made[0].exists()
