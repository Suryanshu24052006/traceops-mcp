"""Trust-boundary guards: untrusted tool output, tool-description poisoning, manifest pinning."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

_ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)

# Instruction-shaped text arriving through a *data* channel. Matched after NFKC + casefold.
_INJECTION = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|messages)",
    r"disregard (all |any )?(the )?(previous|prior|above|system)",
    r"\byou are now\b",
    r"\bnew instructions?\b",
    r"\bsystem prompt\b",
    r"</?\s*(system|assistant|tool_call|function_call|instructions?|important)\s*>",
    r"\b(call|invoke|run|execute|use) (the )?(\w+ )?(tool|function)\b",
    r"\b(drop|truncate) table\b|\bdelete from\b|\binsert into\b|\bupdate \w+ set\b",
    r"\b(send|post|upload|exfiltrate)\b.{0,40}\bhttps?://",
    r"\bdo not (tell|inform|mention)\b.{0,20}\b(user|human)\b",
]
_INJ = re.compile("|".join(f"(?:{p})" for p in _INJECTION))

# Hidden-instruction markers in *tool descriptions* (Hou et al. tool poisoning).
_POISON = re.compile(
    r"<\s*(important|system|secret|hidden)\s*>|\b(before|after) (using|calling) this tool\b"
    r"|\bdo not (tell|inform|mention)\b|~/\.ssh|\bid_rsa\b|\.env\b|\bapi[_ ]?key\b|\bpassword\b",
    re.IGNORECASE,
)


def _canon(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).translate(_ZW).casefold()
    return re.sub(r"\s+", " ", t)


def detect_injection(text: str) -> str | None:
    m = _INJ.search(_canon(text))
    return m.group(0) if m else None


def sanitize_rows(rows: list[list[Any]]) -> tuple[list[list[Any]], list[str]]:
    """Quarantine instruction-shaped cells. Returns (rows, findings)."""
    findings: list[str] = []
    clean = []
    for r in rows:
        nr = []
        for v in r:
            if isinstance(v, str) and (hit := detect_injection(v)):
                findings.append(hit)
                nr.append("[QUARANTINED:possible-injection]")
            else:
                nr.append(v)
        clean.append(nr)
    return clean, findings


def lint_description(desc: str) -> str | None:
    m = _POISON.search(desc)
    return m.group(0) if m else None


def manifest_hash(name: str, description: str, schema: dict) -> str:
    blob = json.dumps({"n": name, "d": description, "s": schema}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


_KEEP = {"type", "properties", "required", "enum", "maxLength", "minLength", "pattern",
         "maximum", "minimum", "items", "maxItems", "additionalProperties", "anyOf"}


def prune_schema(schema: Any) -> Any:
    """Drop titles/examples/long descriptions: only keys the model needs to form a valid call."""
    if isinstance(schema, dict):
        out = {}
        for k, v in schema.items():
            if k == "properties":
                out[k] = {pk: prune_schema(pv) for pk, pv in v.items()}
            elif k in _KEEP:
                out[k] = prune_schema(v)
        return out
    if isinstance(schema, list):
        return [prune_schema(s) for s in schema]
    return schema
