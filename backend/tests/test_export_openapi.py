import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_openapi.py"
spec = importlib.util.spec_from_file_location("export_openapi", SCRIPT)
export_openapi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export_openapi)


def test_models_go_by_module_so_two_areas_rarely_insert_at_the_same_spot(monkeypatch):
    monkeypatch.setattr(export_openapi, "_module_of", lambda: {"Zebra": "arp.a", "Apple": "arp.b", "Mango": "arp.a"})
    schema = {"info": {}, "components": {"schemas": {"Apple": {"b": 1, "a": 2}, "Zebra": {}, "Mango": {}, "Loose-Input": {}, "Body_x": {}}}}
    out = export_openapi.by_module(schema)
    assert list(out["components"]["schemas"]) == ["Mango", "Zebra", "Apple", "Loose-Input", "Body_x"]
    assert list(out["components"]["schemas"]["Apple"]) == ["a", "b"]  # inside a model the keys are still sorted
