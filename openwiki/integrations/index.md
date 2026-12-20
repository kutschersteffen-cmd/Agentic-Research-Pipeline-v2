# Files

- [LLM clients and evidence retrieval](llm-and-retrieval.md) - The single structured-output LLMClient interface and its Anthropic, batch, Gemini and stand-in implementations, covering the disk cache, prompt versioning, validation retries, the separate verifier model and cost accounting, plus how evidence passages are indexed in Postgres and ranked (full-text, MiniLM vectors, optional rerank) before a model sees them.
