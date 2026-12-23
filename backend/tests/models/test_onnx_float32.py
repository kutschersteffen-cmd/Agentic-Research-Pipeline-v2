"""A half-precision model gives the same vectors when it is computed in 32-bit floats."""
import builtins
import logging
from types import SimpleNamespace

import numpy as np
import pytest

from arp.models.onnx_float32 import compute_in_float32

onnx = pytest.importorskip("onnx")
ort = pytest.importorskip("onnxruntime")

IDS = np.array([[1, 4, 2], [0, 3, 3]], dtype=np.int64)


def _embedding(folder, dtype):
    """A stand-in for fastembed's TextEmbedding around a tiny model: word table, constant, layer, cast to 32 bits."""
    rng = np.random.default_rng(0)
    table, layer = rng.standard_normal((5, 8)).astype(dtype), rng.standard_normal((8, 8)).astype(dtype)
    h, f = onnx.helper, onnx.numpy_helper
    nodes = [h.make_node("Gather", ["table", "ids"], ["rows"]),
             h.make_node("Constant", [], ["shift"], value=f.from_array(np.array(0.5, dtype=dtype))),
             h.make_node("Add", ["rows", "shift"], ["moved"]),
             h.make_node("MatMul", ["moved", "layer"], ["mixed"]),
             h.make_node("Cast", ["mixed"], ["out"], to=onnx.TensorProto.FLOAT)]
    graph = h.make_graph(nodes, "g", [h.make_tensor_value_info("ids", onnx.TensorProto.INT64, [None, None])],
                         [h.make_tensor_value_info("out", onnx.TensorProto.FLOAT, [None, None, 8])],
                         [f.from_array(table, "table"), f.from_array(layer, "layer")])
    model = h.make_model(graph, opset_imports=[h.make_opsetid("", 17)], ir_version=8)
    onnx.save(model, folder / "model.onnx")
    session = ort.InferenceSession(folder / "model.onnx", providers=["CPUExecutionProvider"])
    return SimpleNamespace(model=SimpleNamespace(
        model=session, _model_dir=folder, model_description=SimpleNamespace(model_file="model.onnx")))


def test_a_half_precision_model_is_computed_in_32_bits_with_the_same_result(tmp_path):
    embedding = _embedding(tmp_path, np.float16)
    before = embedding.model.model
    want = before.run(None, {"ids": IDS})[0]
    compute_in_float32(embedding)
    assert embedding.model.model is not before
    got = embedding.model.model.run(None, {"ids": IDS})[0]
    assert np.abs(got - want).max() < 0.01  # half precision rounds after every step
    exact = _exact(tmp_path)
    assert np.abs(got - exact).max() < 1e-5  # nothing rounds to 16 bits any more


def _exact(folder):
    weights = {w.name: onnx.numpy_helper.to_array(w).astype(np.float32) for w in onnx.load(folder / "model.onnx").graph.initializer}
    return (weights["table"][IDS] + 0.5) @ weights["layer"]


def test_a_32_bit_model_keeps_its_session(tmp_path):
    embedding = _embedding(tmp_path, np.float32)
    before = embedding.model.model
    compute_in_float32(embedding)
    assert embedding.model.model is before


def test_without_the_onnx_package_the_model_still_runs(tmp_path, monkeypatch, caplog):
    embedding = _embedding(tmp_path, np.float16)
    before, real = embedding.model.model, builtins.__import__

    def no_onnx(name, *args, **kwargs):
        if name == "onnx":
            raise ImportError("no onnx here")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_onnx)
    with caplog.at_level(logging.WARNING):
        compute_in_float32(embedding)
    assert embedding.model.model is before
    assert "arp[embeddings]" in caplog.text


def test_when_the_conversion_fails_the_model_still_runs_and_the_log_says_why(tmp_path, monkeypatch, caplog):
    embedding = _embedding(tmp_path, np.float16)
    before = embedding.model.model

    def full(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(onnx, "save", full)
    with caplog.at_level(logging.WARNING):
        compute_in_float32(embedding)
    assert embedding.model.model is before
    assert "No space left on device" in caplog.text
