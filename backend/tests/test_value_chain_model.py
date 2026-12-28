import threading

import pytest

from arp.research.value_chain.build import build_full
from arp.research.value_chain.model import NotBuilt, UnknownNode, _load, load_value_chain, sector_name
from tests.value_chain_fixture import write_fixture_f

NOT_BUILT = "value chain not built: run arp io build-full and set ARP_VALUE_CHAIN_DIR"


@pytest.fixture(scope="module")
def vc(tmp_path_factory):
    d = tmp_path_factory.mktemp("vc")
    build_full(write_fixture_f(d), d / "out")
    return load_value_chain(d / "out")


def links(vc, node, side, **kw):
    return [(item.node.node_id, round(item.direct, 4), round(item.total, 4)) for item in vc.links(node, side, **kw)]


def ids(items):
    return [i.node.node_id for i in items]


def test_suppliers_total(vc):  # AC-3
    assert links(vc, "CN.2", "suppliers") == [
        ("CN.2", 0.2, 0.2696), ("CN.3", 0.1, 0.1572), ("DE.3", 0.1, 0.1448), ("DE.2", 0.0, 0.0336)]


def test_suppliers_exclude_own(vc):  # AC-4
    assert ids(vc.links("CN.2", "suppliers", exclude_own=True)) == ["CN.3", "DE.3", "DE.2"]


def test_customers_total(vc):  # AC-5
    assert links(vc, "DE.2", "customers") == [
        ("DE.3", 0.2, 0.279), ("CN.3", 0.1, 0.1289), ("DE.2", 0.1, 0.1266), ("CN.2", 0.0, 0.0336)]


def test_customers_exclude_own(vc):  # AC-6
    assert ids(vc.links("DE.2", "customers", exclude_own=True)) == ["DE.3", "CN.3", "CN.2"]


def test_limit_cuts_after_sorting(vc):
    assert ids(vc.links("CN.2", "suppliers", limit=2)) == ["CN.2", "CN.3"]


def test_intensities(vc):  # AC-7, AC-8, AC-8b
    n = vc.node("DE.3")
    assert n.sector == "Other business activities"
    assert (n.region, n.region_label, n.output_meur, n.goods) == ("DE", "DE", 200.0, False)
    assert (n.ghg_t_per_meur, n.energy_tj_per_meur, n.jobs_per_meur, n.va_share) == (0, 0, 10, 0.5)
    n = vc.node("DE.2")
    assert (round(n.ghg_t_per_meur, 4), round(n.energy_tj_per_meur, 4), round(n.jobs_per_meur, 4), round(n.va_share, 4)) == (5, 0.1, 10, 0.3)
    assert n.goods is True
    n = vc.node("CN.3")
    assert (round(n.ghg_t_per_meur, 4), round(n.jobs_per_meur, 4)) == (0.27, 10)


@pytest.mark.parametrize("node_id", ["DE.1", "DE.999", "DE.0", "abc"])
def test_unknown_and_zero_nodes(vc, node_id):  # AC-20
    with pytest.raises(UnknownNode) as e:
        vc.node(node_id)
    assert str(e.value) == f"unknown node '{node_id}'"
    with pytest.raises(UnknownNode):
        vc.links(node_id, "suppliers")


def test_direct_order(vc):  # AC-22c, AC-22d, AC-22f
    sup = vc.links("DE.3", "suppliers", order="direct")
    assert ids(sup) == ["CN.3", "DE.2", "DE.3"]
    assert [round(i.direct, 4) for i in sup] == [0.1, 0.1, 0.1]
    cus = vc.links("DE.3", "customers", order="direct")
    assert ids(cus) == ["DE.3", "CN.2", "DE.2"]
    assert [round(i.direct, 4) for i in cus] == [0.1, 0.05, 0.05]
    assert ids(vc.links("DE.3", "suppliers")) == ["DE.2", "DE.3", "CN.3", "CN.2"]


def test_not_built(tmp_path):
    for d in (None, tmp_path):
        with pytest.raises(NotBuilt) as e:
            load_value_chain(d)
        assert str(e.value) == NOT_BUILT


def test_reload_after_rebuild(tmp_path):
    src = write_fixture_f(tmp_path)
    build_full(src, tmp_path / "out")
    assert load_value_chain(tmp_path / "out").manifest["edition"] == "exiobase-IOT_2022_ixi"
    build_full(src, tmp_path / "out", label="second")
    assert load_value_chain(tmp_path / "out").manifest["edition"] == "second"


def test_concurrent_cold_loads_share_one_object(tmp_path):
    build_full(write_fixture_f(tmp_path), tmp_path / "out")
    _load.cache_clear()
    found, barrier = [], threading.Barrier(2)

    def call():
        barrier.wait()
        found.append(load_value_chain(tmp_path / "out"))

    threads = [threading.Thread(target=call) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(found) == 2 and found[0] is found[1]


def test_rowl_labels(vc):
    from arp.research.value_chain.model import region_label

    assert [region_label(c) for c in ("WA", "WE", "WF", "WL", "WM", "DE")] == [
        "RoW Asia-Pacific", "RoW Europe", "RoW Africa", "RoW Americas", "RoW Middle East", "DE"]


def test_sector_name_drops_only_a_trailing_number_in_brackets():
    assert sector_name("Manufacture of electrical machinery and apparatus n.e.c. (31)") == "Manufacture of electrical machinery and apparatus n.e.c."
    assert sector_name("Mining of copper ores (and concentrates)") == "Mining of copper ores (and concentrates)"
