"""A normal `pip install` copies only the data files named under [tool.setuptools.package-data]. An editable install and
a checkout have them all, so a file nobody listed is first missed where ARP is installed normally."""

import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_every_data_file_of_an_arp_package_is_installed():
    declared = tomllib.loads((BACKEND / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]
    installed = set()
    for package, patterns in declared.items():
        folder = BACKEND / package.replace(".", "/")
        assert (folder / "__init__.py").is_file(), f"package-data names {package}, which is not a package"
        installed.update(f for pattern in patterns for f in folder.glob(pattern))
    data = {f for f in (BACKEND / "arp").rglob("*")
            if f.is_file() and f.suffix not in (".py", ".pyc") and not f.name.startswith(".")}
    missing = sorted(f.relative_to(BACKEND).as_posix() for f in data - installed)
    assert not missing, f"add these to [tool.setuptools.package-data] in pyproject.toml: {missing}"
