"""The name of something a person saves to use again (an Argus extraction profile, a Theme Lab profile or study)."""

from __future__ import annotations

from typing import Annotated

from pydantic import StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^/\\]+$")]
