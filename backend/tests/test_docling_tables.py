"""The table model with the kept picture gives exactly what the shipped one gives. Random weights: nothing is downloaded."""
import runpy

import pytest

pytest.importorskip("docling_ibm_models")
torch = pytest.importorskip("torch")

from docling_ibm_models.tableformer.models.table04_rs import bbox_decoder_rs, transformer_rs  # noqa: E402

from arp.ingestion.docling_tables import keep_the_picture  # noqa: E402

LAYER, BOXES = transformer_rs.TMTransformerDecoderLayer, bbox_decoder_rs.BBoxDecoder


@pytest.fixture
def shipped(monkeypatch):
    """The shipped functions, read from the package's files: an earlier test may have put ours in place already."""
    monkeypatch.setattr(LAYER, "forward", runpy.run_path(transformer_rs.__file__)["TMTransformerDecoderLayer"].forward)
    monkeypatch.setattr(BOXES, "inference", runpy.run_path(bbox_decoder_rs.__file__)["BBoxDecoder"].inference)


def _tables(decoder, boxes, pictures):
    """Each picture written as a table of 12 cells, the way TableModel04_rs.predict does it."""
    out = []
    with torch.no_grad():
        for picture in pictures:
            cells, cache, cell = [], None, torch.ones(1, 1, 512)
            for _ in range(12):
                decoded, cache = decoder(cell, picture, cache)
                cell = decoded[-1:]
                cells.append(decoded[-1])
            out.append((cache, *boxes.inference(picture.view(1, 7, 7, 512)[..., :256], cells)))
    return out


def test_the_kept_picture_changes_no_bit(shipped):
    torch.manual_seed(0)
    decoder = transformer_rs.TMTransformerDecoder(LAYER(d_model=512, nhead=4, dim_feedforward=128), num_layers=3).eval()
    boxes = BOXES("cpu", 32, 16, 512, 512, 2, encoder_dim=512, cnn_layer_stride=1).eval()
    pictures = [torch.randn(49, 1, 512) for _ in range(3)]
    before = _tables(decoder, boxes, pictures)
    keep_the_picture()
    after = _tables(decoder, boxes, pictures)
    assert not torch.equal(before[0][2], before[1][2])  # the pictures give different tables
    for old, new in zip(before, after, strict=True):
        assert all(torch.equal(a, b) for a, b in zip(old, new, strict=True))


def test_the_picture_is_prepared_once_per_table(shipped, monkeypatch):
    decoder = transformer_rs.TMTransformerDecoder(LAYER(d_model=512, nhead=4), num_layers=2).eval()
    keep_the_picture()
    linear, prepared = torch.nn.functional.linear, []

    def counting(x, *args):
        if x.shape[0] == 49:
            prepared.append(x)
        return linear(x, *args)

    monkeypatch.setattr(torch.nn.functional, "linear", counting)
    cache, cell = None, torch.ones(1, 1, 512)
    with torch.no_grad():
        picture = torch.randn(49, 1, 512)
        for _ in range(5):
            decoded, cache = decoder(cell, picture, cache)
            cell = decoded[-1:]
    assert len(prepared) == 2  # once in each of the two layers


def test_a_table_without_cells_has_no_boxes(shipped):
    boxes = BOXES("cpu", 32, 16, 512, 512, 2, encoder_dim=512, cnn_layer_stride=1).eval()
    keep_the_picture()
    classes, coords = boxes.inference(torch.randn(1, 7, 7, 256), [])
    assert len(classes) == len(coords) == 0


def test_every_docling_converter_uses_it(shipped):
    pytest.importorskip("docling")
    from arp.ingestion.local_files import _docling_converter

    _docling_converter.cache_clear()
    before = LAYER.forward
    _docling_converter(False)
    _docling_converter.cache_clear()
    assert LAYER.forward is not before
