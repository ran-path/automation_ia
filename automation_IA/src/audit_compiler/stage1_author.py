from __future__ import annotations

import json
from typing import Any


class ActivityAuthor:
    """Stage 1 adapter.

    v1 supports pre-authored JSON activity text so the deterministic compiler can be
    exercised without a live LLM dependency. A real LLM implementation should return
    the same raw Activity-shaped object and let Gate A decide conformance.
    """

    def author(self, raw_activity_text: str, context: str | None = None) -> Any:
        try:
            return json.loads(raw_activity_text)
        except json.JSONDecodeError as exc:
            raise NotImplementedError(
                "Free-text Stage 1 authoring requires an LLM client. Pass Activity JSON for the local v1 scaffold."
            ) from exc

