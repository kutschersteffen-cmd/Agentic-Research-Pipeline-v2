"""Runs a half-precision fastembed model in 32-bit floats, which a CPU computes about 15 times faster."""

import logging
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


def compute_in_float32(embedding) -> None:
    """Swaps the onnxruntime session of a half-precision model for one with the same weights as 32-bit floats. A CPU has
    no fast half-precision kernels: MiniLM embeds 5 passages a second as shipped and about 70 this way (4 cores), and
    no number of a vector moves by more than 0.001. When that fails, the slow session stays and the log says why."""
    model = getattr(embedding, "model", None)
    if model is None:  # a test's stand-in
        return
    try:
        _swap_session(model)
    except ImportError:
        log.warning("Embedding runs about 15 times slower without the onnx package: pip install 'arp[embeddings]'.")
    except Exception:
        log.warning("Embedding runs about 15 times slower: the model could not be converted to 32-bit floats.", exc_info=True)


def _swap_session(model) -> None:
    import onnx
    import onnxruntime
    from onnx import numpy_helper

    half, single = onnx.TensorProto.FLOAT16, onnx.TensorProto.FLOAT
    proto = onnx.load(Path(model._model_dir) / model.model_description.model_file, load_external_data=False)
    graph = proto.graph
    weights = {w.name: w for w in graph.initializer if w.data_type == half}
    if not weights:
        return
    for i, node in reversed(list(enumerate(graph.node))):
        for attribute in node.attribute:
            if attribute.name == "to" and attribute.i == half:  # a Cast
                attribute.i = single
            if attribute.t.data_type == half:  # a Constant
                weights[f"constant {i}"] = attribute.t
        if node.op_type == "Gather" and weights.pop(node.input[0], None):  # the word table, 4/5 of the file: only the rows read are converted
            rows = node.output[0]
            node.output[0] = f"{rows}_half"
            graph.node.insert(i + 1, onnx.helper.make_node("Cast", [f"{rows}_half"], [rows], to=single))
    for weight in weights.values():
        weight.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(weight).astype("float32"), weight.name))
    del graph.value_info[:]  # the stated types between the nodes; onnxruntime works them out again
    with tempfile.TemporaryDirectory() as folder:  # a session made from bytes would keep them, 330 MB
        path = Path(folder) / "model.onnx"
        onnx.save(proto, path)
        model.model = onnxruntime.InferenceSession(
            path, sess_options=model.model.get_session_options(), providers=model.model.get_providers())
