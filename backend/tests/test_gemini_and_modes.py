from datetime import date
from types import SimpleNamespace

import pytest
from google.genai import errors, types
from pydantic import BaseModel, Field, ValidationError, create_model

from arp.config import Settings
from arp.extraction.steps import MODES, StepSettings, pipeline_shape
from arp.llm.factory import build_llm_client
from arp.llm.gemini_client import GeminiClient
from arp.llm.langchain_client import LangChainAnthropicClient
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMUsage


class Answer(BaseModel):
    value: int


def _response(text: str, prompt=100, out=20, thoughts=5, cached=0, finish=None, blocked=None):
    usage = SimpleNamespace(prompt_token_count=prompt, candidates_token_count=out, thoughts_token_count=thoughts,
                            cached_content_token_count=cached)
    return SimpleNamespace(text=text, usage_metadata=usage, candidates=[SimpleNamespace(finish_reason=finish)],
                           prompt_feedback=SimpleNamespace(block_reason=blocked))


class _Scripted(GeminiClient):
    def __init__(self, tmp_path, replies):
        super().__init__(api_key="k", model="gemini-3.8-flash", cache_dir=tmp_path)
        self.replies, self.sent = list(replies), []

    async def _send(self, contents, config):
        self.sent.append((list(contents), config))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


async def test_a_valid_json_answer_is_validated_and_its_usage_reported(tmp_path):
    client = _Scripted(tmp_path, [_response('{"value": 7}', cached=4096)])
    out, usage = await client.complete_structured(system="sys", prompt="p", output_model=Answer, images=[b"\x89PNG"])
    assert out == Answer(value=7)
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (100, 25, 4096)  # thinking billed as output
    assert (usage.provider, usage.model, usage.attempts) == ("google", "gemini-3.8-flash", 1)
    [(contents, config)] = client.sent
    assert config.system_instruction == "sys" and config.response_mime_type == "application/json"
    assert config.response_json_schema == Answer.model_json_schema()
    assert [p.inline_data is not None for p in contents[0].parts] == [True, False]  # the image comes before the prompt


async def test_invalid_json_is_sent_back_with_its_errors_then_retried(tmp_path):
    client = _Scripted(tmp_path, [_response('{"value": "x"}'), _response("not json"), _response('{"value": 3}')])
    out, usage = await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert (out.value, usage.attempts, usage.input_tokens) == (3, 3, 300)
    retry = client.sent[1][0][-1].parts[0].text
    assert "failed schema validation" in retry and "value" in retry


async def test_retries_run_out_with_the_last_validation_error(tmp_path):
    client = _Scripted(tmp_path, [_response('{"value": "x"}')] * 2)
    with pytest.raises(ValidationError):
        await client.complete_structured(system="s", prompt="p", output_model=Answer, max_validation_retries=1)


async def test_an_unreadable_answer_says_where_it_broke(tmp_path, caplog):
    with pytest.raises(ValidationError, match="no JSON returned: Expecting ',' delimiter at character 12 of 14"):
        await _Scripted(tmp_path, [_response('{"value": 3 "x"}'[:14])]).complete_structured(
            system="s", prompt="p", output_model=Answer, max_validation_retries=0)
    assert "schema level 0, finish None, 25 output tokens" in caplog.text and '{"value": 3 "' in caplog.text


async def test_a_cut_off_answer_is_resent_with_double_the_limit_not_sent_back(tmp_path):
    client = _Scripted(tmp_path, [_response('{"val', finish=types.FinishReason.MAX_TOKENS), _response('{"value": 4}')])
    out, usage = await client.complete_structured(system="s", prompt="p", output_model=Answer, max_tokens=1000)
    assert (out.value, usage.attempts) == (4, 2)
    assert [c.max_output_tokens for _, c in client.sent] == [1000, 2000]
    assert len(client.sent[1][0]) == 1  # the cut-off text is not appended as a model turn


async def test_a_cut_off_answer_that_never_fits_raises_a_clear_error(tmp_path):
    client = _Scripted(tmp_path, [_response('{"val', finish=types.FinishReason.MAX_TOKENS)] * 3)
    with pytest.raises(ValidationError, match="cut off at max_output_tokens=4000"):
        await client.complete_structured(system="s", prompt="p", output_model=Answer, max_tokens=1000)


async def test_a_blocked_answer_raises_at_once(tmp_path):
    client = _Scripted(tmp_path, [_response("", finish=types.FinishReason.SAFETY)])
    with pytest.raises(ValidationError, match="no answer: .*SAFETY"):
        await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert len(client.sent) == 1


_TOO_COMPLEX = {"error": {"code": 400, "message": "The specified schema produces a constraint that has too many states for serving.",
                          "status": "INVALID_ARGUMENT"}}


class Bounded(BaseModel):
    value: int = Field(default=0, ge=0, le=9)


async def test_a_too_complex_schema_is_relaxed_then_moved_into_the_prompt_and_remembered(tmp_path):
    reject = errors.ClientError(400, _TOO_COMPLEX)
    client = _Scripted(tmp_path, [reject, reject, _response('{"value": 2}'), _response('{"value": 3}')])
    out, usage = await client.complete_structured(system="sys", prompt="p", output_model=Bounded)
    assert (out.value, usage.attempts) == (2, 1)
    full, relaxed, in_prompt = (c for _, c in client.sent[:3])
    assert full.response_json_schema == Bounded.model_json_schema()
    assert relaxed.response_json_schema == {"properties": {"value": {"type": "integer"}}, "type": "object", "required": ["value"]}
    assert in_prompt.response_json_schema is None and '"maximum": 9' in in_prompt.system_instruction
    await client.complete_structured(system="sys", prompt="q", output_model=Bounded)
    assert client.sent[3][1].response_json_schema is None  # the next call starts at the level that worked


async def test_a_bare_line_break_inside_a_text_is_read(tmp_path):
    client = _Scripted(tmp_path, [_response('{"text": "capital expenditure (CapEx), \nand operating"}')])
    answer, usage = await client.complete_structured(system="sys", prompt="p", output_model=create_model("Quote", text=(str, ...)))
    assert (answer.text, usage.attempts) == ("capital expenditure (CapEx), \nand operating", 1)


async def test_a_too_complex_schema_does_not_cost_another_one_of_the_same_name(tmp_path):
    reject = errors.ClientError(400, _TOO_COMPLEX)
    client = _Scripted(tmp_path, [reject, reject, _response('{"value": 2}'), _response('{"other": 3}')])
    await client.complete_structured(system="sys", prompt="p", output_model=Bounded)
    small = create_model("Bounded", other=(int, ...))
    await client.complete_structured(system="sys", prompt="p", output_model=small)
    assert client.sent[3][1].response_json_schema == small.model_json_schema()


async def test_other_client_errors_are_not_retried(tmp_path):
    client = _Scripted(tmp_path, [errors.ClientError(400, {"error": {"code": 400, "message": "bad", "status": "INVALID_ARGUMENT"}})])
    with pytest.raises(errors.ClientError):
        await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert len(client.sent) == 1


async def test_extractor_clients_think_low_and_verifiers_keep_the_default(tmp_path):
    s = Settings(_env_file=None, anthropic_api_key=None, gemini_api_key="k", cache_dir=tmp_path)
    assert build_llm_client(s, model="gemini-3.8-flash").thinking_level == "low"
    assert build_llm_client(s, model="gemini-3.8-flash", verifier=True).thinking_level is None
    client = _Scripted(tmp_path, [_response('{"value": 1}')])
    client.thinking_level = "low"
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert client.sent[0][1].thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert _Scripted(tmp_path, []).thinking_level is None


async def test_minimal_thinking_is_sent_as_low(tmp_path):
    """Every Gemini model ARP uses answers 400 to MINIMAL (checked against the live API, 2026-12-22)."""
    client = _Scripted(tmp_path, [_response('{"value": 1}')])
    client.thinking_level = "minimal"
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert client.sent[0][1].thinking_config.thinking_level == types.ThinkingLevel.LOW


async def test_a_repeated_call_comes_from_the_disk_cache_at_no_cost(tmp_path):
    client = _Scripted(tmp_path, [_response('{"value": 7}')])
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    out, usage = await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert out.value == 7 and usage.cached and len(client.sent) == 1
    assert estimate_cost_usd("gemini-3.8-flash", usage) == 0.0


def test_gemini_models_route_to_the_gemini_client(tmp_path):
    s = Settings(anthropic_api_key="a", gemini_api_key="g", cache_dir=tmp_path)
    assert isinstance(build_llm_client(s, model="gemini-4-carbon"), GeminiClient)
    anthropic_only = Settings(anthropic_api_key="a", gemini_api_key=None, cache_dir=tmp_path)
    assert isinstance(build_llm_client(anthropic_only, model="claude-sonnet-5-5"), LangChainAnthropicClient)
    batch = s.model_copy(update={"llm_batch": True})
    assert isinstance(build_llm_client(batch, model="gemini-3.8-flash"), GeminiClient)  # no Gemini batch client: plain calls
    no_anthropic = Settings(anthropic_api_key=None, gemini_api_key="g", cache_dir=tmp_path)
    assert isinstance(build_llm_client(no_anthropic, model="gemini-3.8-flash"), GeminiClient)
    with pytest.raises(RuntimeError, match="ARP_GEMINI_API_KEY"):
        build_llm_client(Settings(anthropic_api_key="a", gemini_api_key=None, cache_dir=tmp_path), model="gemini-4-carbon")


def test_gemini_prices():
    one_m = LLMUsage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert estimate_cost_usd("gemini-3.8-flash", one_m, on=date(2026, 12, 31)) == pytest.approx(4.5)
    assert estimate_cost_usd("gemini-3.8-flash", one_m, on=date(2027, 1, 1)) == pytest.approx(9.0)
    assert estimate_cost_usd("gemini-3.8-flash-eu", one_m, on=date(2027, 1, 1)) == pytest.approx(9.0)
    assert estimate_cost_usd("gemini-helium", one_m.model_copy(update={"cache_read_tokens": 500_000})) == pytest.approx(8.2875)
    assert estimate_cost_usd("gemini-4-carbon", one_m.model_copy(update={"cache_read_tokens": 500_000})) == pytest.approx(22.1)
    assert estimate_cost_usd("gemini-4-argon-eu", one_m) == pytest.approx(24.0)  # answered by Carbon at its price
    assert estimate_cost_usd("gemini-4-neon", one_m) == pytest.approx(18.0)
    assert estimate_cost_usd("gemini-4-neon-eu", one_m) == pytest.approx(18.0)
    assert estimate_cost_usd("gemini-4-hydrogen", one_m) == pytest.approx(9.0)
    assert estimate_cost_usd("gemini-4-hydrogen-eu", one_m) == pytest.approx(9.0)


def test_modes_keep_extractor_and_verifier_apart_and_normal_is_the_default():
    for name, mode in MODES.items():
        assert mode.llm_model != mode.llm_verifier_model, name
        assert mode.llm_model.startswith("gemini-") and mode.llm_verifier_model.startswith("gemini-"), name
    effective = StepSettings.effective(Settings())
    assert all(getattr(effective, k) == v for k, v in MODES["normal"].model_dump(exclude_none=True).items())
    assert pipeline_shape("custom", Settings())["modes"]["cheap"]["llm_model"] == "gemini-4-hydrogen"


async def test_a_run_mode_applies_and_step_settings_override_it(monkeypatch):
    from arp.api.routers import extraction

    seen = {}

    async def fake_dispatch(req, settings, *a):
        seen["settings"] = settings
        return {}

    monkeypatch.setattr(extraction, "_dispatch", fake_dispatch)
    req = extraction.StartRequest(profile="custom", mode="max", step_settings=StepSettings(evidence_max_chunks=5))
    await extraction.start_extraction(req, Settings(), None, None)
    s = seen["settings"]
    assert (s.llm_model, s.llm_verifier_model, s.vision_fallback_enabled) == ("gemini-4-carbon", "gemini-4-neon", True)
    assert s.evidence_max_chunks == 5  # the editor's own setting wins over the mode


def test_router_llm_client_uses_gemini_4_hydrogen(tmp_path):
    from arp.llm.factory import build_router_llm_client

    s = Settings(_env_file=None, anthropic_api_key=None, gemini_api_key="g", cache_dir=tmp_path)
    client = build_router_llm_client(s)
    assert isinstance(client, GeminiClient)
    assert client.model == "gemini-4-hydrogen"
    assert client.thinking_level == "low"
