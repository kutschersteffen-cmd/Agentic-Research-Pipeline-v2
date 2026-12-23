"""The offline model cache of `scripts/launch_jupyter.sh models` and `check`.

`fetch` downloads the models the backend loads itself into HF_HOME, FASTEMBED_CACHE_PATH and DOCLING_ARTIFACTS_PATH
(the launcher points them at ~/.arp/models), honouring HF_ENDPOINT for an internal Hugging Face mirror. `check` reads only that cache and prints
one line per model: `ok model cache <key>` or `FAIL model cache <key>: <reason>`. `up` sets HF_HUB_OFFLINE=1, so a
model missing from the cache fails at once instead of waiting on huggingface.co.

Which models: ARP_LAUNCH_MODELS, registry keys (backend/arp/models/registry.json) separated by spaces; default
`embed rerank nli docling` (hybrid search, rerank, the theme funnel's NLI, and docling's PDF layout, table and OCR
models for parsing). The docling check imports torchvision and builds the converter Argus uses, so a torchvision that does
not match torch (`operator torchvision::nms does not exist`) fails here and not in the first run.
"""

from __future__ import annotations

import os
import sys
import time

DEFAULT_KEYS = "embed rerank nli docling"


def _fetch_tokenizer(offline: bool) -> None:
    """The stored document index counts tokens with the MiniLM tokenizer.json (arp/retrieval/sections.py), which
    fastembed's own cache does not hold."""
    from huggingface_hub import hf_hub_download

    from arp.core.model_registry import entry

    e = entry("embed")
    hf_hub_download(e.hf_id, "tokenizer.json", revision=e.revision, local_files_only=offline)


def load(key: str, *, offline: bool) -> None:
    if key == "embed":  # the names arp.retrieval loads through fastembed, which keeps its own cache
        from fastembed import TextEmbedding

        from arp.retrieval.embeddings import EMBED_MODEL_NAME

        TextEmbedding(EMBED_MODEL_NAME, lazy_load=True, local_files_only=offline)
        _fetch_tokenizer(offline)
    elif key == "rerank":
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        from arp.retrieval.rerank import RERANK_MODEL_NAME

        TextCrossEncoder(RERANK_MODEL_NAME, lazy_load=True, local_files_only=offline)
    elif key == "docling":
        if offline:
            # docling loads its layout model lazily, so a torchvision built for another torch passes
            # initialize_pipeline and fails only on the first PDF; this import fails at once
            import torchvision.ops  # noqa: F401
            from docling.datamodel.base_models import InputFormat

            from arp.ingestion.local_files import _docling_converter

            _docling_converter().initialize_pipeline(InputFormat.PDF)
        else:
            from pathlib import Path

            from docling.utils.model_downloader import download_models

            # what PdfPipelineOptions() uses: layout, TableFormer, RapidOCR; not the code/formula, picture or form models
            download_models(output_dir=Path(os.environ["DOCLING_ARTIFACTS_PATH"]), with_code_formula=False,
                            with_picture_classifier=False, with_form_field_classifier=False)
    else:  # transformers models (arp.models.local), pinned to the registry's revision
        from huggingface_hub import snapshot_download

        from arp.core.model_registry import entry

        e = entry(key)
        # torch weights only: the ONNX, TensorFlow and Flax copies some repos also carry are never loaded
        snapshot_download(e.hf_id, revision=e.revision, local_files_only=offline,
                          ignore_patterns=["*.onnx", "onnx/*", "*.h5", "*.msgpack", "*.ot", "*.tflite"])


RETRY_WAITS = (2, 4, 8, 16)  # seconds before each retry of a download that Hugging Face answered with 429 or 5xx


def _retryable(exc: Exception) -> bool:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return status == 429 or (isinstance(status, int) and 500 <= status <= 599)


def _load_with_retries(key: str, *, offline: bool) -> None:
    for wait in RETRY_WAITS:
        try:
            return load(key, offline=offline)
        except Exception as exc:  # noqa: BLE001 - only a rate limit or a server error is worth another try
            if not _retryable(exc):
                raise
            time.sleep(wait)
    load(key, offline=offline)


def main(command: str) -> int:
    failed = 0
    for key in (os.environ.get("ARP_LAUNCH_MODELS") or DEFAULT_KEYS).split():
        try:
            if command == "fetch":
                _load_with_retries(key, offline=False)
            else:
                load(key, offline=True)
        except Exception as exc:  # noqa: BLE001 - every model gets its line
            failed = 1
            reason = (str(exc).splitlines() or [type(exc).__name__])[0][:200]
            print(f"FAIL model cache {key}: {reason}", flush=True)
        else:
            print(f"ok model cache {key}", flush=True)
    return failed


if __name__ == "__main__":
    if sys.argv[1:] not in (["fetch"], ["check"]):
        sys.exit("usage: jupyter_models.py fetch|check")
    sys.exit(main(sys.argv[1]))
