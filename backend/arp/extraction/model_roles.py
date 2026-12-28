"""The model each of the six roles of an extraction run uses."""

from __future__ import annotations

from arp.config import Settings
from arp.schemas.common import ROLE_SETTING

# role -> (stage, inputs, independent_of, note); adjudicator and vision use the verifier's model until a run names theirs


def effective_models(settings: Settings) -> dict[str, str]:
    """The model each role uses under `settings`."""
    return {role: getattr(settings, setting) or settings.llm_verifier_model for role, setting in ROLE_SETTING.items()}
