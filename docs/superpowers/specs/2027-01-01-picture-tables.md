# Tables in pictures as a choice of the PDF reader

Status: Ordered by the owner on 2027-01-01 10:22 ("Dann die erkennung von grafikwn und anwendung bln paddle nur als weitere wählbare Option")
Slug: `picture-tables`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency, no new setting.
Size: `S`, one PR.

## Summary

Some reports print a table as a picture. No text reader sees its numbers, so no quote can prove them. The Extraction Profile has a setting "PDF reader": Docling, Hybrid, Text only. It gets one more choice, **Docling + tables in pictures (PaddleOCR-VL)**. Docling stays the default, and with it nothing changes.

With the new choice Docling reads the document as before. Code then finds the pages that hold a picture without text of its own, a layout model (PP-DocLayoutV4) finds the tables on them, and PaddleOCR-VL 1.8 reads each table. It is added as a normal table at the end of its page, so search, quotes and checks treat it like any other.

## Decisions

1. **One more value, no new setting.** The choice belongs to how a PDF is read; the stored reading already carries the reader in its key.
2. **Only tables without text of their own.** More than three words of the page's text inside the table and it is left alone: Docling reads it.
3. **No charts.** The model guesses values from the axes (see "Measured").
4. **It needs a graphics card.** Without a usable card, or without the model files, the run goes on with Docling's reading under Docling's key, and the setting says so.
5. **No new dependency.** Both models (Apache-2.0) run with `transformers` and `torch`, which Docling brings. For the offline cache: `ARP_LAUNCH_MODELS="embed rerank nli docling picture_layout picture_reader" scripts/launch_jupyter.sh models`.
6. **A picture filled by tables side by side is read as one.** The right part has no row labels of its own.

## Non-goals

- A default, a recommended template.
- The compute parse service reading pictures: the machine that runs the worker needs the card.
- Charts, photos, handwriting.

## Measured

On a Tesla T4 (16 GB), 2027-01-01, public reports. Card memory used: 2.3 GB. Loading both models: 8 s.

| Pages | Result |
|---|---|
| 7 pages whose table is only a picture (ABN AMRO, AIB, Crédit Agricole), 53 numbers read off the page by eye before | 53 in the right row and column; Docling alone finds 1. 8 to 25 s per page |
| 8 annual reports not used for building it, 216 pages with pictures | none has a table of numbers in a picture; one text table was read; 0.2 to 0.8 s per page looked at |
| Charts in pictures, 2 pages | printed percentages were right, but one chart gave 130 empty rows, and the area charts without printed values gave about 30 guessed figures each |

What the choice adds to the answers, from stored Gemini answers on the ABN AMRO report (no new run): Gemini, which sees page images in lists, already found 29 of 35 values that stand in picture tables. Four of the six missing ones are totals. 28 right values had no proof in the text; the picture tables contain 26 of them. Not measured: answers of a real run with the choice on.

## Acceptance

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | The new reader, a graphics card, a three-page PDF with a picture on page 2 that holds a table | it is read | the table stands at the end of page 2; page starts, Docling's table and its cells still point at their own text; the reading's key ends with `pictures=paddleocr-vl-1.8/1` | unit |
| AC-2 | The same PDF without the picture, or with more than three words of text on it | it is read | exactly Docling's reading | unit |
| AC-3 | The new reader without a graphics card, or with models that do not load | the PDF is read | exactly Docling's reading, under Docling's key; no error | unit |
| AC-4 | No reader chosen | a PDF is read | Docling reads it and no picture is looked for | unit |
| AC-5 | The Extraction Profile with the new choice | the user looks below "PDF reader" | with a card: "Tables that are only a picture are also read, on the graphics card. Charts are not."; without: "Tables in pictures cannot be read here: no usable graphics card or model files. The run goes on with Docling alone." | unit, evaluator |
| AC-6 | A picture at least half filled by tables, two of them side by side | it is read | the whole picture is read as one table; stacked tables stay separate | unit |

Must not change: the default ("Docling"), the three other choices, stored readings (AC-4).
