"""What to tell a person when the model service failed, not this app."""

from arp.platform.llm.base import ModelTimeout

LIMIT_REACHED = "The model service has reached its limit. Try again later."
NO_ANSWER = "The model service did not answer."


def model_failure(exc: Exception) -> str | None:
    """What to tell the user when the model service failed, not this app; None for any other error. By module name: importing
    the model clients here would add seconds to the start."""
    if isinstance(exc, ModelTimeout):  # the client's own retries are used up; a plain TimeoutError is not matched
        return f"{NO_ANSWER} Try again."
    modules = {c.__module__ for c in type(exc).__mro__}
    if "google.genai.errors" not in modules and not {m.partition(".")[0] for m in modules} & {"aiohttp", "anthropic"}:
        return None
    if getattr(exc, "code", None) == 429 or getattr(exc, "status_code", None) == 429:
        return LIMIT_REACHED
    return f"{NO_ANSWER} Try again."
