"""Prep-only patches for building the demo data package in a 4-core cloud session. Import before ARP starts work.

1. Model calls go through the `claude` CLI (claude_cli_llm.py).
2. Docling reads tables with TableFormer's FAST mode instead of ACCURATE: about twice as fast on CPU, same
   layout model and text. The bank workspace keeps the product default.
"""
from __future__ import annotations

import claude_cli_llm  # noqa: F401 -- patches arp.llm.factory on import

import arp.ingestion.local_files as _lf

_original = _lf._docling_converter


def _fast_converter(ocr: bool = True):
    from docling.datamodel.pipeline_options import TableFormerMode

    converter = _original(ocr)
    for option in converter.format_to_options.values():
        opts = getattr(option, "pipeline_options", None)
        if opts is not None and hasattr(opts, "table_structure_options"):
            opts.table_structure_options.mode = TableFormerMode.FAST
    return converter


_lf._docling_converter = _fast_converter
