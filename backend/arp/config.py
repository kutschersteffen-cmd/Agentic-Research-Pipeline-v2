import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, IPvAnyNetwork, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from arp.core.fixed_model import refuse_latest

REPO_ROOT = Path(__file__).resolve().parents[2]


KNOWN_FILING_REGISTERS = ("fr", "jp")  # each slice of spec national-filing-registers adds its register


def _register_names(value: str) -> list[str]:
    return [n.strip().lower() for n in value.split(",") if n.strip()]


class Settings(BaseSettings):
    """Central runtime configuration, loaded from environment / .env."""

    model_config = SettingsConfigDict(env_prefix="ARP_", env_file=".env", extra="ignore", populate_by_name=True)

    # LLM
    anthropic_api_key: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None, description="Google Gemini API key, needed only when a run uses a gemini-* model.")
    frontend_dist: Path | None = Field(
        default=None,
        description="Directory of the built frontend (frontend/dist). When set, the API serves it at / so the app "
        "runs on one port, e.g. behind Jupyter Server Proxy. Build it with VITE_API_BASE=. for a path prefix.",
    )
    preflight_fetch_url: str = Field(
        default="https://www.sec.gov/robots.txt",
        description="URL `arp preflight` downloads to prove outbound document fetches work from this machine.",
    )
    gemini_use_vertex: bool = Field(
        default=False,
        description="Call Gemini through Vertex AI with Google application default credentials instead of "
        "ARP_GEMINI_API_KEY (which is then ignored). Needs ARP_GCP_PROJECT.",
    )
    gemini_base_url: str | None = Field(
        default=None,
        description="Base URL of a Gemini-compatible gateway (e.g. a company AI access layer) instead of Google's "
        "endpoint. Keep the real address in .env only.",
    )
    gemini_token_provider: str | None = Field(
        default=None,
        description="Short-lived token instead of ARP_GEMINI_API_KEY, as `module:Name`: a class (built once with no "
        "arguments) or an object whose `token` attribute is read again every gemini_token_ttl_seconds and after a "
        "401/403, so an expiring OAuth token is renewed. The module must be importable, e.g. on PYTHONPATH.",
    )
    gemini_token_ttl_seconds: int = Field(
        default=300,
        ge=0,
        description="How long a GeminiClient reuses a token from gemini_token_provider before reading it again. gcloud "
        "hands out its cached token until minutes before it expires, so this stays short (300 s); a refused token "
        "(401/403, or 400 for an expired key) is replaced at once. 0 reads it before every call.",
    )
    gemini_timeout_seconds: float = Field(
        default=180.0,
        gt=0,
        description="Timeout of one Gemini generate call. Long structured answers with thinking can take minutes, so "
        "this is longer than the embedding one.",
    )
    gemini_embed_timeout_seconds: float = Field(default=30.0, gt=0, description="Timeout of one Gemini embedding call.")
    gemini_timeout_retries: int = Field(
        default=1,
        ge=0,
        le=3,
        description="How often a Gemini call that timed out is sent again before the timeout is raised. 408/429/5xx "
        "answers are retried by the SDK itself (up to 4 times, exponential backoff).",
    )
    gcp_project: str | None = Field(default=None, description="Google Cloud project for Vertex AI calls.")
    gcp_location: str = Field(default="global", description="Vertex AI location.")
    standins_dir: Path | None = Field(
        default=None,
        description="Test stand-ins: web search, source fetches and model calls answered from fixture files in this "
        "folder (arp/standins.py). For tests only; refused together with a model API key.",
    )
    llm_model: str = Field(default="gemini-3.8-flash")
    llm_verifier_model: str = Field(
        default="gemini-helium",
        description="Model used for every independent Verifier/Kritiker call (extraction, financials), "
        "deliberately different from llm_model. An extractor and a verifier that run on the same model can "
        "repeat the same failure mode instead of catching it -- correlated errors the Advocate/Opposing/"
        "Adjudicator debate's differing prompts don't fix, because the underlying weights are identical. "
        "Set equal to llm_model to opt back into the old single-model behavior.",
    )
    agent_router_model: str = Field(
        default="gemini-4-hydrogen",
        description="Ultra-fast Gemini model (google-genai) used for low-latency (<3s) agent turn routing.",
    )
    agent_known_questions: bool = Field(
        default=True, description="Answer common questions (a figure of a company, a ranking, a portfolio's holdings) without a model call.",
    )
    gemini_thinking_level: Literal["minimal", "low", "medium", "high"] = Field(
        default="low",
        description="Default Gemini thinking level for non-verifier calls (minimal, low, medium, high).",
    )
    gemini_router_thinking_level: Literal["minimal", "low", "medium", "high"] = Field(
        default="low",
        description="Gemini thinking level for the fast agent turn router. The current Gemini models refuse `minimal`, so it is sent as `low`.",
    )
    adjudicator_model: str | None = Field(
        default=None, description="Model for the adjudicator call on a typed verifier disagreement; unset: the verifier's model.",
    )
    vision_model: str | None = Field(
        default=None, description="Model for the page-image check of a not-grounded value; unset: the verifier's model.",
    )
    gemini_fallback_model: str = Field(
        default="gemini-3.8-flash",
        description="Gemini model that replaces a non-Gemini model built by build_llm_client when no legacy key is set.",
    )
    gemini_fallback_verifier_model: str = Field(
        default="gemini-4-neon",
        description="Gemini model that replaces llm_verifier_model in fallback mode. Kept distinct from "
        "gemini_fallback_model by default so the verifier remains independent of the extractor.",
    )
    llm_cache_enabled: bool = Field(default=True)
    # The optional steps before extraction (arp/extraction/pre_steps.py),
    # switched on per run from the Extraction screen's node editor.
    pre_identity_enabled: bool = Field(default=False, description="Resolve each company's website/CIK before extraction.")
    pre_content_search_enabled: bool = Field(default=False, description="Find the homepage and crawl it for report links.")
    pre_document_mgmt_enabled: bool = Field(default=False, description="Download found documents and take stock of each company's documents.")
    pre_parse_index_enabled: bool = Field(default=False, description="Parse and chunk every document once before the per-item steps.")
    llm_cache_refresh: bool = Field(
        default=False,
        description="Skip reading the LLM disk cache but keep writing it. Set per run by a restart from the Extract step.",
    )
    llm_verifier_cache_refresh: bool = Field(
        default=False, description="The same for the verifier client only. Set per run by a restart from the Verify step."
    )
    llm_prompt_cache_enabled: bool = Field(
        default=True,
        description="Anthropic server-side prompt caching (distinct from llm_cache_enabled's disk cache). "
        "Tags the system prompt + tool schema as a 5-minute-TTL cache breakpoint on every call -- safe to enable "
        "broadly since every agent's system prompt is a fixed constant per call site; below the model's "
        "cacheable-prefix minimum it's a documented no-op, not a wasted write.",
    )

    chromium_path: str | None = Field(
        default=None, description="Chromium binary for the HTML deck renderer; unset = Playwright's own browser (python -m playwright install chromium)."
    )

    # Paths (all file-based storage lives under these)
    auth_mode: Literal["local", "dev"] = Field(default="dev", description="'local': bearer token looked up in users_file. 'dev' (default for now): requests from loopback or dev_trusted_networks are signed in as dev_user (approver); everyone else still needs a token.")
    users_file: Path = Field(default=REPO_ROOT / "config" / "users.json", description="JSON file mapping bearer tokens to users and roles; see config/users.example.json.")
    dev_user: str = Field(default="dev", description="user_id/name used for the loopback dev bypass when auth_mode is 'dev'.")
    dev_trusted_networks: list[IPvAnyNetwork] = Field(
        default=[],
        description="Extra CIDRs the dev bypass trusts besides loopback, e.g. the Docker bridge (172.16.0.0/12) when the published port is bound to 127.0.0.1. Ignored in 'local' mode.",
    )
    allowed_origins: list[str] = Field(default=["http://localhost:5173", "http://127.0.0.1:5173"], description="CORS allow-list for the browser frontend. In dev mode, a request with any other Origin gets no bypass.")
    trusted_hosts: list[str] = Field(
        default=["localhost", "127.0.0.1", "[::1]", "backend", "testserver"],
        description="Host headers the API answers (TrustedHostMiddleware; blocks DNS rebinding). 'testserver' is FastAPI's TestClient.",
    )
    runs_dir: Path = Field(default=REPO_ROOT / "runs")
    schema_registry_dir: Path = REPO_ROOT / "schemas"
    identifier_map_path: Path = REPO_ROOT / "data" / "identifier_map.jsonl"
    taxonomies_dir: Path = Field(default=REPO_ROOT / "taxonomies")
    scorecards_dir: Path = Field(default=REPO_ROOT / "scorecards", description="Holdout reports of `arp golden-set theme`.")
    confidence_calibration_path: Path | None = Field(
        default=None, description="Written by `arp golden-set calibrate`; defaults to scorecards_dir/confidence_calibration.json."
    )
    portfolios_dir: Path = Field(default=REPO_ROOT / "portfolios")
    qa_audit_path: Path | None = Field(default=None, description="Q&A audit log; defaults to portfolios_dir/qa_audit.jsonl.")
    documents_dir: Path = Field(default=REPO_ROOT / "data" / "documents")
    xbrl_dir: Path = Field(default=REPO_ROOT / "data" / "xbrl")
    vds_customer_id: int | None = Field(
        default=None,
        description="ISS customer id of the Vote Disclosure Service export, ARP_VDS_CUSTOMER_ID. `scripts/ingest_vds.py` "
        "writes it on every fund and meeting row and shows it in the voting exports.",
    )
    vds_data_dir: Path | None = Field(
        default=None,
        description="Folder with the ISS VDS files (`meetings_<year>.json`, `ballots_<year>.jsonl`, `funds.json`), ARP_VDS_DATA_DIR. "
        "With `vds_auto_load` on, the worker checks it once a day and loads the files that are new or changed.",
    )
    vds_auto_load: bool = Field(
        default=False,
        description="ARP_VDS_AUTO_LOAD: the worker loads new VDS files by itself. Turn it on only after "
        "`scripts/ingest_vds.py --dry-run` showed what the first load changes.",
    )
    esg_api_base_url: str | None = Field(  # corporate ESG provider; ARP_ESG_API_URL (or ARP_ESG_API_BASE_URL)
        default=None,
        validation_alias=AliasChoices("ARP_ESG_API_URL", "ARP_ESG_API_BASE_URL"),
    )
    esg_api_token: str | None = None  # Bearer token, ARP_ESG_API_TOKEN: never logged or stored in a load detail
    news_api_url: str = "https://api.refinitiv.com"  # Refinitiv Data Platform; ARP_NEWS_API_URL (portfolio/news/api_source.py)
    news_api_client_id: str | None = None  # RDP service account, ARP_NEWS_API_CLIENT_ID
    news_api_client_secret: str | None = None  # ARP_NEWS_API_CLIENT_SECRET: never logged or stored in a load detail
    # The engagement tracker control (spec outlook-tracker-control, docs/OUTLOOK_ALADDIN.md). Outlook: an app sign-in at Microsoft Graph.
    outlook_tenant_id: str | None = None
    outlook_client_id: str | None = None
    outlook_client_secret: str | None = None
    outlook_mailbox: str | None = Field(default=None, description="The mailbox whose calendar holds the engagement meetings.")
    outlook_sender: str | None = Field(default=None, description="The mailbox that sends the reminders; unset: outlook_mailbox.")
    outlook_graph_url: str = "https://graph.microsoft.com/v1.0"
    outlook_login_url: str = "https://login.microsoftonline.com"
    openalex_api_key: str | None = Field(default=None, description="Free key of the study database OpenAlex; without one it allows about 100 searches a day.")
    aladdin_url: str | None = Field(default=None, description="Our Aladdin address, https://<client>.blackrock.com. Keep the real one in .env only.")
    aladdin_api: Literal["research_notes", "engagements"] = Field(default="research_notes", description="Which Investment Research API holds the entries.")
    aladdin_api_key: str | None = None
    aladdin_client_id: str | None = Field(default=None, description="Sign-in by OAuth client credentials; else aladdin_username.")
    aladdin_client_secret: str | None = None
    aladdin_token_url: str | None = Field(default=None, description="Unset: <aladdin_url>/api/oauth2/default/v1/token.")
    aladdin_username: str | None = None
    aladdin_password: str | None = None
    aladdin_filter: list[str] = Field(default=[], description="Which entries are engagements, in Aladdin's filter language, as a JSON list.")
    aladdin_date_field: str | None = Field(default=None, description="The custom field of a research note that holds the day of the meeting.")
    aladdin_template_id: str | None = Field(default=None, description="Template of a new entry: an id for research notes, a name for engagements.")
    aladdin_template_version: int = 1
    aladdin_category: str | None = None
    aladdin_permission_groups: list[str] = Field(default=[], description="Who may read a new entry, as a JSON list.")
    app_url: str | None = Field(default=None, description="Where people open ARP; the reminders link to it.")
    publishing_schedule_enabled: bool = Field(default=False)  # daily re-ground sample
    publish_state_dir: Path = REPO_ROOT / "data" / "publish"
    reground_sample_size: int = Field(default=20, ge=0)
    max_upload_bytes: int = Field(default=100_000_000, description="Largest manual document upload accepted, in bytes.")
    max_download_bytes: int = Field(default=200_000_000, description="Largest single document a crawl or discovery download keeps, in bytes.")
    max_request_bytes: int = Field(default=250_000_000, description="Largest multipart/form-data request accepted, in bytes (whole body).")
    max_body_bytes: int = Field(default=20_000_000, description="Largest request of any other kind accepted, in bytes (whole body).")
    desk_uploads_dir: Path = Field(
        default=REPO_ROOT / "data" / "desk_uploads",
        description="Reports uploaded into Research Desk chats, as <dir>/<chat id>/<upload id>/<file name>.",
    )
    cache_dir: Path = Field(default=REPO_ROOT / "backend" / ".cache")
    document_store_dir: Path = Field(
        default=REPO_ROOT / "backend" / ".document_store",
        description="SQLite content-addressed cache of parsed document text; see arp.storage.document_store.",
    )
    argus_bench_cases: Path | None = Field(default=None, description="Cases file a profile test measures against; default: the retrieval golden set.")
    argus_bench_documents_dir: Path | None = Field(default=None, description="Where a profile test finds the case documents; default: documents/ beside the cases file.")
    argus_bench_labels: Path | None = Field(default=None, description="RecordGoldenCase JSON (`golden-set export-labels`): adds extraction accuracy and cost to a profile test.")
    discovery_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".discovery_state")
    vote_monitoring_window_days: int = Field(default=365, description="Days a vote stays in the monitoring window.")
    stewardship_streams_dir: Path = Field(default=REPO_ROOT / "stewardship_streams", description="Stewardship process page: one JSON file per client stream (envisioned policy, review decisions, built policy).")
    reports_dir: Path = Field(default=REPO_ROOT / "reports", description="Presentation/Reporting Tool: one directory per generated report (manifest, request, plan, rendered output file).")
    report_templates_dir: Path = Field(default=REPO_ROOT / "report_templates", description="Presentation/Reporting Tool: ingested .pptx template style profiles + the original template file each is cloned from.")
    report_images_dir: Path = Field(default=REPO_ROOT / "report_images", description="House deck: uploaded images staged until a report request names them (POST /api/reports/images).")

    # Batch / concurrency
    max_concurrent_llm_calls: int = Field(default=8)
    rfp_max_concurrent_llm_calls: int = Field(default=16, description="Model calls at once while an RFP file is read and answered.")
    llm_batch: bool = Field(
        default=False,
        description="Send LLM calls through the Message Batches API (50% cheaper, slower). Set per run (arp.llm.factory.batch_settings), never globally: ARP_LLM_BATCH=true is rejected.",
    )
    batch_concurrency: int = Field(default=1000, description="max_concurrent_llm_calls for a batch run.")
    batch_scheduled_run_types: list[str] = Field(
        default=[], description="Scheduled run types that run in batch mode (opt-in; emerging_themes is the only one wired)."
    )
    max_concurrent_downloads: int = Field(default=4)
    max_concurrent_parses: int = Field(
        default=4, description="Bounds concurrent off-loop document parses; the default executor allows 32."
    )

    document_cache_enabled: bool = Field(default=True)
    pdf_hybrid_routing_enabled: bool = Field(
        default=False,
        description="Hybrid PDF parse: prose pages through PyMuPDF4LLM, table pages and scans through Docling (with OCR "
        "only for scans), blank pages skipped, finished pages checkpointed. Needs the [parsing] extra. "
        "Off: Docling reads the whole document. A compute service must run with the same setting.",
    )
    pdf_parser: Literal["docling", "hybrid", "text"] = Field(
        default="docling",
        description="Which reader parses PDFs (a settings profile can choose it per run, spec argus-profile-keys): "
        "docling = Docling (or the hybrid parse when pdf_hybrid_routing_enabled is on); hybrid = the hybrid parse with "
        "the `tables` preset; text = PyMuPDF's page text only (fastest, no tables, no OCR).",
    )
    pdf_hybrid_preset: Literal["high_recall", "balanced", "tables"] = Field(
        default="high_recall",
        description="Which PDF pages count as table pages: high_recall (almost every designed page), balanced, or tables "
        "(3 lines with 2 numbers or 5 aligned rows; measured to send 20-35 % of pages to Docling).",
    )
    docling_tableformer_mode: Literal["auto", "fast", "accurate"] = Field(
        default="auto",
        description="Docling TableFormer mode for the hybrid parse: auto uses fast on a CPU and accurate on a CUDA GPU.",
    )
    docling_batch_pages: int = Field(
        default=8,
        ge=1,
        le=64,
        description="Maximum number of PDF pages processed in a single Docling micro-batch.",
    )
    docling_page_checkpoint_dir: Path | None = Field(
        default=None,
        description="Directory for per-page atomic Docling checkpoints; defaults to document_store_dir/parse_checkpoints.",
    )
    docling_keep_checkpoints: bool = Field(
        default=False,
        description="Keep per-page Docling checkpoints on disk after a full PDF parse completes.",
    )
    vision_fallback_enabled: bool = Field(
        default=False,
        description="When an extracted value's citation fails the text grounding check, render the cited PDF page "
        "and have the verifier model read the figure off the image (arp/extraction/vision_check.py). A match clears "
        "the not-grounded review reason on fields that are not high-risk. Off by default: one image call per such value.",
    )
    hybrid_retrieval_enabled: bool = Field(
        default=True,
        description="Adds a local-embedding vector ranking, fused with BM25 via reciprocal rank fusion, to "
        "select_relevant_chunks in the theme-matching and extraction/financials pipelines. On by default: BM25 "
        "alone misses vocabulary gaps between a field's seed keywords and how a company actually phrases a "
        "disclosure (e.g. 'e-mobility transition' vs. seed keyword 'electrification'), and the embedding model is "
        "multilingual (see arp/retrieval/embeddings.py) so this also covers DE-language disclosures the old "
        "English-only default couldn't meaningfully rank. Set false to fall back to pure BM25 (the old default), "
        "e.g. to reproduce prior runs exactly.",
    )
    section_chunking_enabled: bool = Field(
        default=False,
        description="Split a document at its markdown headings before the sentence-aware split, so no chunk "
        "crosses a heading (arp/ingestion/parsing.py). Off until the retrieval recall gate shows it helps.",
    )
    section_min_chars: int = Field(
        default=800, description="With section_chunking_enabled: a shorter section is joined with the ones that follow it."
    )
    small_to_big_enabled: bool = Field(
        default=True,
        description="Extraction fields rank small pieces (small_chunk_chars) and hand the extractor each winning piece's "
        "parent: its 800-3,500-character section, else today's chunk (arp/ingestion/parsing.py). BM25 backend only.",
    )
    small_chunk_chars: int = Field(default=800, description="With small_to_big_enabled: the most characters in a ranked piece.")
    context_headers_enabled: bool = Field(
        default=True,
        description="BM25 and embeddings index each chunk with a header line (title, fiscal period, heading path; "
        "plus a table line for table passages). Evidence, grounding and citations still use the chunk text "
        "(arp/retrieval/index_text.py).",
    )
    doc_tree_enabled: bool = Field(
        default=False,
        description="Build and store each fetched document's section tree with model-written summaries and key "
        "terms (arp/ingestion/doc_tree.py). Never used as evidence.",
    )
    tree_context_enabled: bool = Field(
        default=False,
        description="With context_headers_enabled: BM25 and embeddings also index each chunk with its document-tree "
        "node's summary and key terms, read from the stored tree (never built at retrieval). Evidence, grounding and "
        "citations still use the chunk text (arp/retrieval/index_text.py).",
    )
    tree_summary_model: str = Field(default="gemini-4-hydrogen", description="Fast Gemini model for the document tree's summaries.")
    tree_leaf_chars: int = Field(default=6000, description="Characters of a leaf's text sent for its summary.")
    rerank_enabled: bool = Field(
        default=False,
        description="Reorders the top rerank_candidates retrieved chunks per extraction field with a local "
        "multilingual cross-encoder (arp/retrieval/rerank.py) before the best evidence_max_chunks go to the "
        "extractor. Opt-in (ARP_RERANK_ENABLED=true): the model downloads on first use "
        "(~0.57 GB) and scoring 40 chunks took ~47 s on a 4-core CPU; if it can't load, retrieval order is kept.",
    )
    rerank_candidates: int = Field(default=40, description="How many top-ranked chunks the reranker rescoring sees.")
    evidence_rerank_top: int = Field(
        default=30, ge=5, le=200,
        description="How many top fused passages the evidence service's rerank stage (evidence_profile=rerank) sees.",
    )
    embed_model: Literal["minilm", "e5-large", "bge-m3", "gemini"] = Field(
        default="minilm",
        description="Embedder of hybrid retrieval's vector ranking. e5-large and bge-m3 run only on arp-models "
        "(compute_models_url); gemini calls gemini_embed_model through the Gemini settings (key, Vertex or gateway). "
        "Without them, or when a call fails, a field is ranked with minilm (arp/retrieval/select_evidence.py).",
    )
    gemini_embed_model: str = Field(
        default="gemini-embedding-001",
        description="Gemini embedding model for embed_model=gemini. A gateway may need its own name for it "
        "(e.g. with a location suffix: gemini-embedding-001-eu).",
    )
    gemini_embed_dim: int = Field(
        default=768,
        ge=128,
        le=3072,
        description="output_dimensionality sent with every Gemini embedding call (the model returns 3072 by default). "
        "768 is one of Google's recommended sizes and stays under pgvector's 2,000-dimension index limit; "
        "chunk_embeddings.embedding is untyped, so any size fits without a schema change. Vectors are cached per "
        "model and size, so changing it re-embeds.",
    )
    gemini_embed_batch: int = Field(
        default=100,
        ge=1,
        le=250,
        description="Texts per Gemini embedding call. Lower it (down to 1) if a gateway rejects batched calls.",
    )
    rerank_model: Literal["auto", "cross-encoder", "minilm-en", "colbert"] = Field(
        default="cross-encoder",
        description="Which reranker runs when rerank_enabled: auto picks minilm-en for local CPU English and "
        "cross-encoder otherwise; cross-encoder uses bge-reranker; minilm-en uses ms-marco-MiniLM-L-6-v2; "
        "colbert runs on arp-models only.",
    )
    # Cloud Run GPU services (arp/compute/). Empty = compute locally.
    compute_parse_url: str | None = Field(default=None, description="arp-parse service URL: PDF parsing on a GPU.")
    model_device: str = Field(
        default="auto",
        description="Device for the models the backend loads itself: auto (GPU when visible, else CPU), cpu, "
        "or cuda (fail if no GPU)",
    )
    compute_models_url: str | None = Field(default=None, description="arp-models service URL: rerank and embeddings.")
    models_universe_funnel_enabled: bool | None = Field(
        default=None,
        description="Theme runs: score each company x activity pair with embeddings -> cross-encoder -> NLI "
        "(arp/research/funnel.py) after evidence is gathered, and skip the LLM debate for pairs it screens out. "
        "Unset: only for themes with a tuned entry in the thresholds file; true: every theme; false: none. "
        "With compute_models_url unset the models run in the backend process (NLI needs the `models` extra); "
        "when they fail, the pair goes to the debate.",
    )
    funnel_thresholds_path: Path | None = Field(
        default=None, description="Theme funnel thresholds JSON; unset means the packaged funnel_thresholds.json."
    )
    compute_bucket: str | None = Field(default=None, description="Cloud Storage bucket PDFs are uploaded to for parsing.")
    # str, not Path: an empty env value must stay empty (Path("") is ".").
    compute_credentials_file: str | None = Field(
        default=None, description="Absolute path to the arp-client service-account JSON key."
    )
    evidence_max_chunks: int = Field(default=12, description="Chunks of evidence handed to the extractor per field.")
    evidence_reading: Literal["passages", "pages"] = Field(
        default="passages",
        description="What the extractor, verifier and adjudicator read: the best passages, or the whole pages they stand "
        "on, each as text and image (arp/extraction/page_evidence.py).",
    )
    evidence_max_pages: int = Field(default=6, ge=1, le=20, description="Pages per field when evidence_reading is pages.")
    evidence_profile: Literal["fulltext", "lean", "rerank"] = Field(
        default="lean",
        description="Stages of the evidence service (arp/retrieval/evidence.py): fulltext = section map + Postgres "
        "full-text; lean = plus MiniLM vectors fused with it (no PyTorch); rerank = plus the BGE reranker.",
    )
    evidence_gate_enabled: bool = Field(
        default=False,
        description="Evidence gate (arp/extraction/evidence_gate.py): a cheap model drops retrieved passages that cannot "
        "help answer a field before extraction. Turn on only after `arp golden-set run --gate on` passes.",
    )
    evidence_gate_model: str = Field(default="gemini-4-hydrogen", description="Fast Gemini model the evidence gate asks.")
    evidence_gate_min_keep: int = Field(default=3, ge=0, description="Top-ranked passages the gate always keeps.")
    evidence_gate_breaker: int = Field(default=3, ge=1, description="Gate failures in a row that switch it off for the run.")
    evidence_gate_timeout_s: float = Field(default=20.0, gt=0, description="Seconds before a gate call counts as failed.")
    extraction_group_size: int = Field(
        default=0, ge=0,
        description="Opt-in: extract this many non-high-risk fields per model call, over their merged evidence (at most "
        "2 x evidence_max_chunks), in schema order. Each field is still verified, adjudicated and grounded on its own; "
        "a field the group call leaves out, or a failed group call, falls back to its own call. 0 or 1: one call per field.",
    )

    # Precision controls
    grounding_fuzzy_threshold: float = Field(
        default=0.92, description="Min normalized similarity for a citation quote to count as grounded."
    )
    confidence_review_threshold: float = Field(
        default=0.6, description="Extractions/matches below this confidence are routed to the review queue."
    )
    second_review_sample_rate: float = Field(
        default=0.1, ge=0.0, le=1.0, description="Share of approvals, chosen per item key, that also get a second review."
    )
    bulk_accept_sample_rate: float = Field(
        default=0.2, ge=0.0, le=1.0, description="Share of bulk-accepted items, chosen per item key, re-checked by a second reviewer."
    )
    review_quality_dir: Path = Field(
        default=REPO_ROOT / "data" / "review_quality",
        description="Reviewer quality loop: known.jsonl (which items are known answers) and extraction_cases.json "
        "(gold cases grown from second-confirmed corrections). Never shown to reviewers.",
    )
    review_analytics_dir: Path = Field(
        default=REPO_ROOT / "data" / "review_analytics",
        description="Monthly reviewer error analytics: one {YYYY-MM}.json of correction reasons by field, model and document type.",
    )
    review_analytics_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".review_analytics_state")
    review_analytics_schedule_enabled: bool = Field(default=False)  # daily; writes the previous month once it has ended
    schedule_poll_seconds: int = Field(default=60, ge=1, description="How often a running scheduler checks the database for a schedule saved by another process (ARP_SCHEDULE_POLL_SECONDS).")
    plan_worker_seconds: float = Field(default=5.0, ge=0, description="How often the plan worker in `arp worker run` scans for plans to run; 0 turns it off (`arp plan worker` runs the same loop on its own).")
    job_slots: int = Field(default=8, ge=1, description="Jobs one `arp worker run` process runs at once (ARP_JOB_SLOTS).")
    job_lease_seconds: float = Field(default=60, gt=0, description="How long a running job's lease lasts without a heartbeat; after that another worker takes the job over (ARP_JOB_LEASE_SECONDS).")
    job_heartbeat_seconds: float = Field(default=15, gt=0, description="How often a worker renews its jobs' leases and looks for expired ones; at most a third of the lease (ARP_JOB_HEARTBEAT_SECONDS).")
    jobs_in_process: bool = Field(default=False, description="Tests only: the API runs the jobs it enqueued itself, through the same claim, instead of waiting for `arp worker run` (ARP_JOBS_IN_PROCESS).")
    sandbox_url: str = Field(default="http://127.0.0.1:8790", description="The `sandbox/` service that runs exploration code.")
    sandbox_py_token_seconds: float = Field(default=90.0, gt=0, le=120, description="Lifetime of an exploration's tool token, longer than its 60 s run; at most 120 s.")
    exploration_max_cost_usd: float = Field(
        default=0.50, gt=0, description="Model cost cap of one multi-turn exploration (ARP_EXPLORATION_MAX_COST_USD); "
        "a turn that would pass it is recorded as stopped and not run.")
    sandbox_shared_secret: str | None = Field(
        default=None,
        description="Sent as X-Sandbox-Secret on every call to sandbox_url; the sandbox requires it when it has the same "
        "ARP_SANDBOX_SHARED_SECRET. Required when auth_mode is 'local'.",
    )
    known_answer_rate: float = Field(
        default=0.05, ge=0.0, le=1.0,
        description="Known-answer items seeded per open review item when `golden-set seed-known-answers` gets no --count.",
    )

    # Engagement & voting stewardship module
    # SEC EDGAR requires a descriptive User-Agent identifying the requester.
    edgar_user_agent: str = Field(default="Agentic Research Pipeline research@example.com")
    edgar_submissions_ttl_hours: float = Field(
        default=24.0, description="Filings list changes over time, so this cache (unlike the accession-keyed filing-document cache) expires."
    )
    xbrl_facts_enabled: bool = Field(
        default=True,
        description="Resolve CapEx/R&D totals for EDGAR filers directly from SEC's structured XBRL companyfacts API "
        "before running the LLM extractor on those figures -- what's already machine-readable is never estimated "
        "by an LLM. On by default: it's a free, no-key SEC endpoint with no configuration required, unlike the "
        "revenue/CapEx catalogue cascade (which needs a user-supplied file). Segment-level figures and CapEx/R&D "
        "descriptions still always go through the LLM pipeline -- XBRL tagging isn't standardized enough for those.",
    )
    xbrl_facts_ttl_hours: float = Field(default=24.0 * 7, description="companyfacts cache TTL -- lower churn than the filings-list cache.")
    esef_enabled: bool = Field(
        default=True,
        description="Fetch the latest ESEF (European iXBRL) annual report of each company with an LEI from esef_index_url. "
        "On by default; ARP_ESEF_ENABLED=false turns it off. ESEF files already on disk (.xhtml, .zip) are read either way.",
    )
    esef_index_url: str = Field(default="https://filings.xbrl.org", description="filings.xbrl.org-style ESEF filing index.")
    filing_registers: str = Field(
        default="fr,jp",
        description="The national filing registers the document search asks, comma separated (arp/discovery/registers). "
        "Empty turns the step off. Known: " + ", ".join(KNOWN_FILING_REGISTERS) + ".",
    )
    edinet_api_key: SecretStr | None = Field(
        default=None, description="Free key of the Japanese register EDINET, issued by the Financial Services Agency. Without it the register is not asked.")

    # Indirect (input-output) exposure tier. Off unless value_chain_dir is set
    # (or a run asks for the bundled sample); see docs/METHODOLOGY.md.
    indirect_exposure_review_threshold: float = Field(
        default=0.3, description="Structural exposure share above which a no-direct-evidence company is flagged."
    )
    value_chain_dir: Path | None = Field(
        default=None, description="Directory written by arp io build-full; unset disables FLOWS_TO and the indirect-exposure tier."
    )

    # Standards mapping (NACE/NAICS/SIC/GICS). Each resolves independently
    # to a real, configured file; falls back to the bundled illustrative
    # sample only when --use-sample-standards is passed explicitly. NACE/
    # NAICS/SIC paths point at an official ISIC correspondence CSV
    # (isic_code,target_code,target_label); the GICS path points at a
    # sector/industry reference CSV (code,label,level) -- GICS structure
    # below sector level is MSCI/S&P-licensed, so it isn't bundled.
    nace_crosswalk_path: Path | None = Field(default=None, description="ISIC Rev.4 -> NACE Rev.2 correspondence CSV.")
    naics_crosswalk_path: Path | None = Field(default=None, description="ISIC Rev.4 -> NAICS correspondence CSV.")
    sic_crosswalk_path: Path | None = Field(default=None, description="ISIC Rev.4 -> SIC correspondence CSV.")
    gics_reference_path: Path | None = Field(default=None, description="GICS code/label/level reference CSV (requires a GICS license for the full structure).")
    company_gics_path: Path | None = Field(default=None, description="User-supplied company_id,gics_code CSV mapping each company to its 8-digit GICS sub-industry code.")

    # Revenue/CapEx exposure resolution (catalogue -> extraction -> qualitative
    # debate cascade). Thresholds mirror MSCI's published revenue-share bands.
    revenue_exposure_pure_play_threshold: float = Field(default=0.5)
    revenue_exposure_significant_threshold: float = Field(default=0.2)
    revenue_exposure_minor_threshold: float = Field(default=0.05)
    theme_revenue_share_enabled: bool = Field(default=False, description="Theme runs read XBRL segment revenue as reported/modelled shares.")
    revenue_share_modelled_low_factor: float = Field(default=0.3)
    revenue_share_modelled_high_factor: float = Field(default=0.5)
    sector_activity_min_pct: float = Field(
        default=10, description="A NACE class counts as an activity of a company (`CompanyRef.activity_codes`) from this share of its published group revenue.")


    # Theme exposure layers (arp/research/exposure_layers.py): S = w1*L1 + w2*L2 + w3*L3.
    # Checked by layer_params, not here, so a bad value fails only the layers, never app start.
    theme_layer_w1: float = Field(default=0.45)
    theme_layer_w2: float = Field(default=0.35)
    theme_layer_w3: float = Field(default=0.20)
    theme_layer_decay: float = Field(default=0.85)
    theme_layer_max_hops: int = Field(default=2)

    # Cross-method arbitration (Step 4): a weighted composite ranking score
    # layered on top of exposure_estimate/revenue_exposure/indirect_exposure/
    # rd_exposure, never blending into or overwriting them -- see
    # arp.research.arbitration and docs/METHODOLOGY.md. Defaults are
    # documented, reasonable starting points, not empirically tuned against
    # a labeled eval set.
    arbitration_disagreement_threshold: float = Field(
        default=0.4, description="Included signals spanning more than this (0-1) are flagged as disagreeing rather than silently averaged."
    )
    arbitration_mid_band_low: float = Field(default=0.3, description="Composite scores in [low, high] are routed for review.")
    arbitration_mid_band_high: float = Field(default=0.7)
    arbitration_weight_qualitative_debate: float = Field(default=0.6, description="Weight for the Advocate/Opposing/Adjudicator debate's exposure_estimate.")
    arbitration_weight_revenue_catalogue: float = Field(default=1.0, description="Weight for a deterministic, user-supplied revenue-catalogue hit.")
    arbitration_weight_revenue_extracted: float = Field(default=0.8, description="Weight for an LLM-extracted, grounded revenue percentage.")
    arbitration_weight_revenue_reported: float = Field(default=1.0, description="Weight for a reported XBRL segment revenue share.")
    arbitration_weight_revenue_modelled: float = Field(default=0.4, description="Weight for a modelled (segment-description) revenue share.")
    arbitration_weight_indirect: float = Field(default=0.3, description="Weight for the sector-level input-output structural exposure signal.")
    arbitration_weight_rd_intensity: float = Field(default=0.5, description="Weight for Method C's extracted R&D-intensity signal.")
    arbitration_weight_news_mentions: float = Field(default=0.2, description="Weight for Method C's web-search news-mention signal (the weakest/noisiest).")

    # Web discovery
    discovery_user_agent: str = Field(default="ARP-DiscoveryBot/0.1 (+research use; respects robots.txt)")
    discovery_webhook_url: str | None = Field(default=None)
    discovery_max_crawl_depth: int = Field(default=2)
    discovery_max_pages_per_company: int = Field(default=40)
    discovery_request_delay_seconds: float = Field(default=1.0)
    discovery_schedule_enabled: bool = Field(default=False)
    discovery_schedule_interval_hours: float = Field(default=24.0)
    discovery_schedule_universe_path: Path | None = Field(default=None)
    # Event-driven refresh (E20): a new or updated filing starts an extraction run per configured schema.
    event_refresh_enabled: bool = Field(default=False, description="Start extraction runs when discovery records a new or updated document.")
    event_refresh_schema_ids: list[str] = Field(default=[], description="Released schemas each new filing is extracted with.")
    event_refresh_max_runs_per_day: int = Field(default=20, description="Cap on refresh runs started per UTC day.")
    event_refresh_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".event_refresh_state")

    # Emerging Themes Scanner ("Tool 0" -- arp/emerging_themes/). Ingests
    # public news/filings/regulatory flow across a universe, clusters it
    # with lineage tracking, and proposes bottom-up candidate themes into
    # the taxonomy DRAFT/ratify workflow. Requires the `emerging_themes`
    # extra (pip install -e ".[emerging_themes]").
    emerging_themes_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".emerging_themes_state")
    emerging_themes_schedule_enabled: bool = Field(default=False)
    emerging_themes_schedule_interval_hours: float = Field(
        default=168.0, description="Weekly by default -- matches the lineage-tracking window the Detect layer links periods across."
    )
    emerging_themes_schedule_universe_path: Path | None = Field(default=None)
    emerging_themes_lookback_days: int = Field(default=14, description="How far back each Ingest pass looks for new mentions.")
    emerging_themes_full_scan_max_items: int = Field(
        default=1000, description="A full scan with the signal store reads at most this many stored items, newest first."
    )
    emerging_themes_light_scan_enabled: bool = Field(
        default=False, description="Whether the daily light scan starts enabled by default."
    )
    emerging_themes_light_scan_lookback_days: int = Field(
        default=2, description="How far back each daily light scan fetches mentions."
    )
    emerging_themes_min_independent_sources: int = Field(
        default=2, description="A cluster needs at least this many distinct source URLs before it can become a candidate."
    )
    emerging_themes_min_action_score: float = Field(
        default=0.34,
        description="Roadmap P3: a cluster needs at least this share of member evidence describing a concrete "
        "corporate action (capex/hiring/orders/capacity/partnership), not just a mention, before it can become a "
        "candidate -- the 'talk vs. walk' gate.",
    )
    emerging_themes_cluster_stability_reruns: int = Field(
        default=3, description="Reseeded UMAP/HDBSCAN reruns for the pre-LLM cluster-stability gate; a cluster must survive most of them."
    )
    emerging_themes_min_cluster_size: int = Field(default=3, description="HDBSCAN min_cluster_size.")
    emerging_themes_gdelt_max_records: int = Field(default=75, description="Per-query cap on GDELT DOC 2.0 API results.")
    theme_tracking_max_role_calls: int = Field(
        default=100, ge=0,
        description="Company role calls per tracked week (a live run tracks two weeks); the most mentioned theme-company pairs first, 0 means none.",
    )
    theme_tracking_enabled: bool = Field(
        default=True, description="Track the catalog's tracked themes on the week's signal texts after every full radar run."
    )
    theme_tracking_query_terms_per_activity: int = Field(
        default=2, description="Seed keywords per activity of a tracked theme put in its radar query; 0 adds none."
    )
    theme_tracking_max_queries: int = Field(
        default=40, ge=0, description="Cap on the number of extra radar queries, one per tracked theme; 0 adds none."
    )
    theme_tracking_max_terms_per_query: int = Field(
        default=8, ge=0, description="Cap on the terms in one tracked theme's radar query (its terms are joined with OR); 0 adds none."
    )
    emerging_themes_company_exposure_enabled: bool = Field(
        default=True,
        description="Roadmap G4: classify each candidate's companies by role (beneficiary/enabler/adopter/"
        "transition_candidate/bottleneck_owner/negatively_exposed/ambiguous) and score Risk/Momentum/"
        "Evidence-quality -- one extra LLM call per company per candidate. On by default like every other "
        "optional Tool 0 signal; the heavier Revenue/Capex/Demand/Enablement dimensions are resolved separately, "
        "post-promotion, by re-running Tool 1's existing theme-run pipeline against the new taxonomy.",
    )

    # Standing background agents (arp/agents/) -- both clone
    # discovery/scheduler.py's AsyncIOScheduler + JSON-persisted-config
    # pattern exactly. Never auto-apply anything: Taxonomy Researcher only
    # ever writes a new DRAFT taxonomy version (ratification stays a
    # separate, human-only step); Calibration Agent only ever logs flags
    # for a human to act on.
    taxonomy_researcher_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".taxonomy_researcher_state")
    taxonomy_researcher_schedule_enabled: bool = Field(default=False)
    taxonomy_researcher_schedule_interval_hours: float = Field(default=168.0, description="Weekly by default -- taxonomies don't need daily rescanning.")
    taxonomy_researcher_min_authority_score: float = Field(
        default=0.6, description="Minimum LLM-assessed authority_score for a discovered source to feed a proposal."
    )
    taxonomy_researcher_max_sources: int = Field(
        default=3, description="Top-N ranked authority-source candidates used per taxonomy scanned."
    )

    calibration_agent_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".calibration_state")
    calibration_agent_schedule_enabled: bool = Field(default=False)
    calibration_agent_schedule_interval_hours: float = Field(default=24.0)

    # Agentic company identity resolution (arp/discovery/identity_*.py) --
    # a separate enrichment run, not part of the discovery crawl above.
    identity_resolution_confidence_threshold: float = Field(
        default=0.7,
        description="Stricter than the general confidence_review_threshold: a wrong identity match is coherently "
        "wrong (well-cited documents about the wrong company) with no downstream mechanical check, unlike a "
        "citation grounding.py can catch.",
    )
    identity_resolution_max_search_results: int = Field(default=5)

    # Portfolio risk & exposure monitoring

    # Continuous monitoring & alerting (arp/portfolio/monitoring/). Clones
    # discovery/scheduler.py's AsyncIOScheduler + JSON-persisted-config
    # pattern -- see CalibrationAgentScheduler for the closer analog: this
    # agent also only ever raises alerts for a human to act on, never
    # auto-resolves anything.
    portfolio_monitoring_state_dir: Path = Field(default=REPO_ROOT / "backend" / ".portfolio_monitoring_state")
    portfolio_monitoring_schedule_enabled: bool = Field(default=False)
    portfolio_monitoring_schedule_interval_hours: float = Field(default=6.0)
    portfolio_monitoring_news_min_severity: str = Field(
        default="medium", description="Minimum NewsRiskFlag.severity that opens a news_controversy alert."
    )

    # Transition Barrier Assessment (arp/transition_barrier/). The 105-cell
    # matrix itself is bundled static data and always readable; only the
    # source-refresh pipeline is gated, since it makes live outbound requests.
    transition_barrier_refresh_enabled: bool = Field(
        default=False,
        description="Enables the EUR-Lex source-refresh pipeline, which makes live outbound requests. Off by default; "
        "the bundled matrix is queryable regardless. A refresh never rewrites an H/M/L rating -- it queues "
        "candidates for human review.",
    )
    transition_barrier_staleness_days: int = Field(
        default=548,
        description="Days after which a matrix cell counts as stale (default 18 months). Tracked separately from "
        "confidence: a high-confidence rating that has not been re-checked in 18 months is stale, not "
        "low-confidence.",
    )
    transition_barrier_data_dir: Path = Field(
        default=REPO_ROOT / "backend" / "arp" / "transition_barrier" / "data",
        description="Directory holding criteria_schema.json, assessment_scores.json and source_registry.json.",
    )
    transition_alignment_data_dir: Path = Field(
        default=REPO_ROOT / "backend" / "arp" / "transition_alignment" / "data",
        description="Directory holding benchmarks.json (capex benchmarks, R&D tests, redlines, ACT levers, assumptions).",
    )

    skip_cutover_check: bool = Field(
        default=False,
        description="Start the API and CLI even when the schema is not current or file-era runs are not imported.",
    )
    # Postgres with pgvector: the system of record (arp/db/models.py,
    # arp/storage/postgres_models.py; see docs/METHODOLOGY.md "Storage").
    postgres_dsn: str | None = Field(
        default=None,
        description="SQLAlchemy DSN, e.g. postgresql+psycopg://user:pass@host:5432/arp. Required: Postgres is the "
        "system of record (companies, runs, review, facts, documents, embeddings, holdings), so the app and CLI "
        "refuse to start without it. Create or upgrade the schema with `arp db init-postgres`.",
    )
    postgres_pool_size: int = Field(
        default=10,
        description="Connections each process keeps pooled: a batch writes up to max_concurrent_llm_calls (8) "
        "companies at once, plus a few API requests.",
    )
    postgres_max_overflow: int = Field(
        default=6,
        description="Extra connections beyond postgres_pool_size under load (to_thread's worker threads, the API's "
        "thread pool). (ARP_API_WORKERS + 1) x (pool_size + max_overflow + 8 for kept values) should stay under max_connections - 3: "
        "the API processes plus `arp worker run`. Postgres' default of 100 is enough for 3 API workers with every connection in use; "
        "4 workers with 120 clients took 90 (4 workers x 40 hit 99 and failed).",
    )

    warm_up: bool = Field(
        default=True,
        description="The API makes the values behind its first screens right after start-up, in the background, so that the first reader "
        "does not wait for them.",
    )

    blob_store_dir: Path = Field(
        default=REPO_ROOT / "data" / "blobs",
        description="Local store for each captured document's original bytes (<dir>/<key[:2]>/<key>).",
    )
    retention_runs_days: int = Field(
        default=3650, ge=365, description="Run files are deleted only once the newest of them is this old."
    )
    retention_decision_logs_days: int = Field(
        default=3650, ge=365, description="Review decision/co-sign logs and snapshots/ files, each by its own age."
    )
    retention_originals_days: int = Field(
        default=3650, ge=365, description="Stored originals in blob_store_dir, by file age."
    )
    retention_desk_uploads_days: int = Field(
        default=30, ge=1, description="Research Desk uploads not saved to a company are deleted after this many days."
    )
    trace_retention_days: int = Field(
        default=365, ge=0,
        description="Model calls of extraction runs (prompts, answers, chunks) older than this are deleted nightly by the "
        "worker; 0 keeps them forever.",
    )

    @field_validator("filing_registers")
    @classmethod
    def _known_registers(cls, value: str) -> str:
        unknown = [n for n in _register_names(value) if n not in KNOWN_FILING_REGISTERS]
        if unknown:
            raise ValueError(f"ARP_FILING_REGISTERS names {', '.join(unknown)}; known registers: {', '.join(KNOWN_FILING_REGISTERS)}.")
        return value

    @property
    def filing_register_names(self) -> list[str]:
        return _register_names(self.filing_registers)

    @field_validator("model_device", mode="before")
    @classmethod
    def _model_device_known(cls, value: object) -> str:
        text = str(value).strip().lower()
        if text in ("auto", "cpu", "cuda"):
            return text
        if text:
            logging.getLogger(__name__).warning(
                "ARP_MODEL_DEVICE=%r is not auto, cpu or cuda; using auto", str(value))
        return "auto"

    @field_validator("llm_batch")
    @classmethod
    def _llm_batch_per_run_only(cls, value: bool) -> bool:
        # batch_settings sets it via model_copy, which skips validators.
        if value:
            raise ValueError(
                "llm_batch is set per run (the batch switch / batch_settings), never globally: unset ARP_LLM_BATCH"
            )
        return value

    @field_validator("frontend_dist", mode="before")
    @classmethod
    def _frontend_dist_is_a_build(cls, value: object) -> object:
        if value in (None, ""):
            return None
        if not (Path(str(value)) / "index.html").is_file():
            raise ValueError(f"ARP_FRONTEND_DIST {value} is not a directory with an index.html.")
        return value

    @property
    def gemini_available(self) -> bool:
        return self.gemini_use_vertex or bool(self.gemini_api_key) or bool(self.gemini_token_provider)

    @model_validator(mode="after")
    def _fixed_model_versions(self) -> "Settings":
        refuse_latest(getattr(self, name) for name in type(self).model_fields if name.endswith("_model"))
        return self

    @model_validator(mode="after")
    def _heartbeat_inside_lease(self) -> "Settings":
        if self.job_heartbeat_seconds > self.job_lease_seconds / 3:
            raise ValueError("job_heartbeat_seconds must be at most job_lease_seconds / 3")
        return self

    @model_validator(mode="after")
    def _vertex_needs_project(self) -> "Settings":
        if self.gemini_use_vertex and not self.gcp_project:
            raise ValueError("ARP_GEMINI_USE_VERTEX is true but ARP_GCP_PROJECT is not set.")
        return self

    @model_validator(mode="after")
    def _standins_only_without_model_key(self) -> "Settings":
        if self.standins_dir is None:
            return self
        if self.anthropic_api_key or self.gemini_api_key:
            raise ValueError(
                "ARP_STANDINS_DIR is set together with a model API key; stand-ins are for tests only. Unset one of them."
            )
        if self.gemini_use_vertex:
            raise ValueError("ARP_STANDINS_DIR is set together with ARP_GEMINI_USE_VERTEX; stand-ins are for tests only. Unset one of them.")
        if not self.standins_dir.is_dir():
            raise ValueError(f"ARP_STANDINS_DIR {self.standins_dir} is not a directory.")
        return self

    def ensure_dirs(self) -> None:
        for d in (
            self.runs_dir,
            self.taxonomies_dir,
            self.portfolios_dir,
            self.documents_dir,
            self.xbrl_dir,
            self.cache_dir,
            self.document_store_dir,
            self.discovery_state_dir,
            self.event_refresh_state_dir,
            self.stewardship_streams_dir,
            self.reports_dir,
            self.report_templates_dir,
            self.report_images_dir,
            self.emerging_themes_state_dir,
            self.taxonomy_researcher_state_dir,
            self.calibration_agent_state_dir,
            self.portfolio_monitoring_state_dir,
            self.review_analytics_state_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
