"""Token accounting and history compression (no tokenizer dependency)."""

from __future__ import annotations

import math
from collections import Counter
from typing import Iterable


def estimate_tokens(text: str) -> int:
    """~4 chars/token heuristic. Conservative (rounds up); swap for a real tokenizer if needed."""
    return math.ceil(len(text) / 4) if text else 0


def _clip(text: str, max_tokens: int) -> str:
    max_chars = max_tokens * 4
    return text if len(text) <= max_chars else text[: max(0, max_chars - 1)] + "…"


def summarize_history(messages: Iterable[dict], cap: int = 800) -> str:
    """Compress multi-turn history to <= `cap` tokens.

    Newest turns are kept verbatim (clipped); older turns collapse into a one-line digest of
    roles, tools used and error types. Deterministic, so it is cheap and testable.
    """
    msgs = list(messages)
    digest_reserve = min(120, cap // 4)
    budget = cap - digest_reserve
    kept: list[str] = []
    used = 0
    cut = len(msgs)
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        line = f"{m.get('role', '?')}: {_clip(str(m.get('content', '')), 150)}"
        t = estimate_tokens(line) + 1
        if used + t > budget:
            break
        kept.append(line)
        used += t
        cut = i
    older = msgs[:cut]
    parts: list[str] = []
    if older:
        tools = Counter(m["tool"] for m in older if m.get("tool"))
        errors = Counter(m["error_type"] for m in older if m.get("error_type"))
        digest = f"[earlier: {len(older)} turns; tools={dict(tools)}; errors={dict(errors)}]"
        parts.append(_clip(digest, digest_reserve - 1))
    parts.extend(reversed(kept))
    out = "\n".join(parts)
    # Hard guarantee regardless of heuristics above.
    return _clip(out, cap) if estimate_tokens(out) > cap else out
