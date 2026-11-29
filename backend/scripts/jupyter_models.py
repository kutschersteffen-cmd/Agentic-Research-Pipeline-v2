"""The offline model cache of `scripts/launch_jupyter.sh models` and `check`.

`fetch` downloads the models the backend loads itself into HF_HOME and FASTEMBED_CACHE_PATH (the launcher points both
at ~/.arp/models), honouring HF_ENDPOINT for an internal Hugging Face mirror. `check` reads only that cache and prints
one line per model: `ok model cache <key>` or `FAIL model cache <key>: <reason>`. `up` sets HF_HUB_OFFLINE=1, so a
model missing from the cache fails at once instead of waiting on huggingface.co.

Which models: ARP_LAUNCH_MODELS, registry keys (backend/arp/models/registry.json) separated by spaces; default
`embed rerank nli` (hybrid search, rerank and the theme funnel's NLI).
"""

from __future__ import annotations

import os
import sys

DEFAULT_KEYS = "embed rerank nli"


def load(key: str, *, offline: bool) -> None:
    if key == "embed":  # the names arp.retrieval loads through fastembed, which keeps its own cache
        from fastembed import TextEmbedding

        from arp.retrieval.embeddings import EMBED_MODEL_NAME

        TextEmbedding(EMBED_MODEL_NAME, lazy_load=True, local_files_only=offline)
    elif key == "rerank":
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        from arp.retrieval.rerank import RERANK_MODEL_NAME

        TextCrossEncoder(RERANK_MODEL_NAME, lazy_load=True, local_files_only=offline)
    else:  # transformers models (arp.models.local), pinned to the registry's revision
        from huggingface_hub import snapshot_download

        from arp.core.model_registry import entry

        e = entry(key)
        # torch weights only: the ONNX, TensorFlow and Flax copies some repos also carry are never loaded
        snapshot_download(e.hf_id, revision=e.revision, local_files_only=offline,
                          ignore_patterns=["*.onnx", "onnx/*", "*.h5", "*.msgpack", "*.ot", "*.tflite"])


def main(command: str) -> int:
    failed = 0
    for key in (os.environ.get("ARP_LAUNCH_MODELS") or DEFAULT_KEYS).split():
        try:
            load(key, offline=command == "check")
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
