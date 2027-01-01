"""The two models behind the PDF reader `docling_pictures` (arp/ingestion/picture_tables.py): PP-DocLayout finds the tables on
a page image, PaddleOCR-VL reads one. Both run on the graphics card only, one picture at a time."""

from __future__ import annotations

import threading
from functools import cache

from arp.core.model_registry import entry

MAX_PIXELS = 1280 * 28 * 28  # as the model card sets it
MAX_TOKENS = 4096
END = "</s>"
_LOCK = threading.Lock()


def find_tables(image) -> list[tuple[int, ...]]:
    """The tables on the page image: left, top, right, bottom in pixels."""
    import torch

    with _LOCK, torch.no_grad():
        processor, model = _models("layout")
        inputs = processor(images=image, return_tensors="pt").to(model.device)
        found = processor.post_process_object_detection(model(**inputs), target_sizes=[image.size[::-1]])[0]
    return [tuple(int(v) for v in box) for label, box in zip(found["labels"].tolist(), found["boxes"].tolist(), strict=True)
            if model.config.id2label[label] == "table"]


def read_table(image) -> str:
    """The cell marks the model writes for one table; empty when it does not come to an end, as on a picture it cannot read."""
    message = {"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": "Table Recognition:"}]}
    with _LOCK:
        processor, model = _models("reader")
        size = {"shortest_edge": processor.image_processor.size["shortest_edge"], "longest_edge": MAX_PIXELS}
        inputs = processor.apply_chat_template(
            [message], add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            processor_kwargs={"images_kwargs": {"size": size}}).to(model.device)
        written = model.generate(**inputs, max_new_tokens=MAX_TOKENS, do_sample=False, use_cache=True)  # the model's own config turns the cache off
    cells = processor.decode(written[0, inputs["input_ids"].shape[-1]:], skip_special_tokens=False)
    return cells.removesuffix(END) if cells.endswith(END) else ""


@cache
def _models(part: str):
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageTextToText, AutoModelForObjectDetection, AutoProcessor

    load_processor, load_model, dtype = {
        "layout": (AutoImageProcessor, AutoModelForObjectDetection, torch.float32),
        "reader": (AutoProcessor, AutoModelForImageTextToText, torch.float16)}[part]
    e = entry(f"picture_{part}")
    return (load_processor.from_pretrained(e.hf_id, revision=e.revision),
            load_model.from_pretrained(e.hf_id, revision=e.revision, dtype=dtype).to("cuda").eval())
