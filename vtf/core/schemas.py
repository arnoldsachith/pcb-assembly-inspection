"""Answer schemas: ONE definition shared by the prompt text, the reference answers and the scorer.

The schemas themselves are configuration: each domain pack lists its question types in domain.json.
Every question type names a schema. The schema says
  - the exact JSON template shown to the model,
  - the allowed values for enum fields,
  - how the scorer compares a prediction with the reference.
"""
from __future__ import annotations

import json
from pathlib import Path

_PLUGINS = Path(__file__).resolve().parent.parent / "plugins"


def _load():
    """Every domain pack declares its question types and answer forms in its domain.json."""
    out = {}
    for f in sorted(_PLUGINS.glob("*/domain.json")):
        for name, s in json.loads(f.read_text(encoding="utf-8")).get("questions", {}).items():
            if name in out and out[name] != s:
                raise ValueError(f"question type {name!r} is defined differently by two domains ({f.parent.name})")
            out[name] = s
    return out


# kind -> how the scorer compares (generic): defect_list (set of ref+type, plus verdict), pair_list, ref_list, text_field
SCHEMAS = _load()


def prompt_block(schema_name: str) -> str:
    """The text appended to every question: the exact JSON format and its rules."""
    s = SCHEMAS[schema_name]
    rules = "\n".join(f"- {r}" for r in s["rules"])
    return ("Reply with ONLY a JSON object in exactly this format, with no other text:\n"
            f"{s['template']}\nRules:\n{rules}")
