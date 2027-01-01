"""What the template asks for beyond a field's name, text and words, as the model drafts it (spec schema-template)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.schemas.datapoints import CheckConfig, FieldDataType
from arp.schemas.schema_template import NUMERIC, TEMPLATE

# The entries of `TemplateDraft`; the other entries of the template are drafted under their own names already.
_DRAFTED = ("Group", "Whose value", "Which part", "Words for the part", "Which value", "Measured against", "What does not count", "Limits of the value")
_KEYS = {"Limits of the value": ["min_value", "max_value", "non_negative"]}

TEMPLATE_PROMPT = "Also fill these entries of the template. Leave out what the text you are given does not say; never guess.\n" + "\n".join(
    f"- {', '.join(_KEYS.get(e.name, e.keys))} ({e.name}; {e.needed.lower()}): {e.how} Example: {e.example}" for e in TEMPLATE if e.name in _DRAFTED)


class TemplateDraft(BaseModel):
    """The entries as the model answers them. An entry that does not fit the field is dropped, so it shows as missing."""

    group: str | None = None
    whose: Literal["company", "part", "either"] | None = None
    part: str | None = None
    part_words: list[str] = Field(default_factory=list)
    value_kind: Literal["actual", "base_year", "target", "change"] | None = None  # "either" is a person's choice, never the model's
    measured_against: str | None = None
    does_not_count: str | None = None
    min_value: float | None = None
    max_value: float | None = None
    non_negative: bool = False

    def entries(self, data_type: FieldDataType) -> dict:
        """The keys of `FieldDefinition` that the answer fills for a field of this type."""
        out: dict = {"group": (self.group or "").strip()[:60] or None, "whose": self.whose, "does_not_count": self.does_not_count}
        if self.whose == "part":
            out |= {"part": self.part, "part_words": self.part_words}
        if data_type in NUMERIC:
            low, high = self.min_value, self.max_value
            if low is not None and high is not None and low > high:
                low = high = None
            out |= {"value_kind": self.value_kind, "measured_against": self.measured_against,
                    "check_config": CheckConfig(min_value=low, max_value=high, non_negative=self.non_negative)}
        return out
