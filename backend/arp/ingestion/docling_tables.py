"""Docling's table model without its repeated work: same result bit for bit, in less than half the time on a CPU.

The model (TableFormer in docling-ibm-models) writes a table cell by cell and looks at the same picture of the table
each time. As shipped, it prepares that picture anew for every cell in every layer, which was most of the time of
reading a report. Here the prepared picture is kept until the next table. The two functions below replace the shipped
ones and do the same calculations in the same order; tests/test_docling_tables.py compares them with the originals,
so a docling-ibm-models upgrade that changes the model turns that test red."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from torch import Tensor


def keep_the_picture() -> None:
    """Puts the two functions in place, for every converter in this process. Only one document is converted at a time
    (`_DOCLING_LOCK` in local_files.py), so one kept picture per layer is enough."""
    from docling_ibm_models.tableformer.models.table04_rs.bbox_decoder_rs import BBoxDecoder
    from docling_ibm_models.tableformer.models.table04_rs.transformer_rs import TMTransformerDecoderLayer

    TMTransformerDecoderLayer.forward = _next_cell
    BBoxDecoder.inference = _cell_boxes


def _next_cell(self: Any, tgt: Tensor, memory: Tensor) -> Tensor:
    """One decoder layer for the newest cell. `tgt`: the cells so far, `memory`: the picture."""
    cell = tgt[-1:]
    cell = self.norm1(cell + self.self_attn(cell, tgt, tgt, need_weights=False)[0])
    cell = self.norm2(cell + _look_at_picture(self.multihead_attn, cell, memory))
    return self.norm3(cell + self.linear2(self.activation(self.linear1(cell))))


def _look_at_picture(attention: Any, cell: Tensor, memory: Tensor) -> Tensor:
    """`attention(cell, memory, memory)`, with the keys and values of `memory` made only once."""
    import torch.nn.functional as F

    size, heads = attention.embed_dim, attention.num_heads

    def per_head(x: Tensor) -> Tensor:  # (length, batch, size) -> (batch, heads, length, size per head)
        length, batch, _ = x.shape
        return x.contiguous().view(length, batch * heads, size // heads).transpose(0, 1).view(batch, heads, length, -1)

    cell_weight, picture_weight = attention.in_proj_weight.split([size, 2 * size])
    cell_bias, picture_bias = attention.in_proj_bias.split([size, 2 * size])
    kept = getattr(attention, "arp_kept_picture", None)
    if kept is None or kept[0] is not memory:
        keys, values = F.linear(memory, picture_weight, picture_bias).chunk(2, dim=-1)
        kept = attention.arp_kept_picture = (memory, per_head(keys), per_head(values))
    query = per_head(F.linear(cell, cell_weight, cell_bias))
    seen = F.scaled_dot_product_attention(query, kept[1], kept[2])
    return attention.out_proj(seen.permute(2, 0, 1, 3).contiguous().view(-1, size)).view(cell.shape)


def _cell_boxes(self: Any, encoder_out: Tensor, tag_H: list[Tensor]) -> tuple[Tensor, Tensor]:
    """The class and the box of every cell. Everything that depends only on the picture is made before the loop."""
    import torch

    if not tag_H:
        return torch.empty(0), torch.empty(0)
    if hasattr(self, "_input_filter"):
        encoder_out = self._input_filter(encoder_out.permute(0, 3, 1, 2)).permute(0, 2, 3, 1)
    picture = encoder_out.view(1, -1, encoder_out.size(3))
    attention, start = self._attention, self._init_hidden_state(picture, 1)
    picture_part = attention._encoder_att(picture)
    start_part = attention._language_att(start).unsqueeze(1)
    gate = self._sigmoid(self._f_beta(start))
    classes, boxes = [], []
    for cell in tag_H:
        cell_part = attention._tag_decoder_att(cell).unsqueeze(1)
        weights = attention._softmax(attention._full_att(attention._relu(picture_part + cell_part + start_part)).squeeze(2))
        hidden = gate * (picture * weights.unsqueeze(2)).sum(dim=1) * start
        boxes.append(self._bbox_embed(hidden).sigmoid()[0])
        classes.append(self._class_embed(hidden)[0])
    return torch.stack(classes), torch.stack(boxes)
