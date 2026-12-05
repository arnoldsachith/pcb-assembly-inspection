"""Deterministic answer extraction and scoring. No model is ever used to judge an answer.

Two separate failure kinds are kept apart:
  format_ok = False  -> the reply had no valid JSON in the required shape (a formatting failure)
  correct   = False  -> the JSON was valid but the content was wrong (a vision/reasoning failure)
"""
from __future__ import annotations

import json
import math
import re

from .schemas import SCHEMAS


def extract_json(text: str):
    """Return (obj, note). Takes the LAST parseable top-level JSON object in the reply."""
    if not text:
        return None, "empty reply"
    t = re.sub(r"```(?:json)?", "", text)
    found = None
    depth, start = 0, None
    for i, ch in enumerate(t):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    found = json.loads(t[start:i + 1])
                except json.JSONDecodeError:
                    pass
    if found is None:
        return None, "no valid JSON object"
    note = "" if t.strip().startswith("{") and t.strip().endswith("}") else "extra text around JSON"
    return found, note


def _norm(s):
    return re.sub(r"[^A-Z0-9_]", "", str(s).strip().upper().replace(" ", "_").replace("-", "_"))


def _defect_set(obj, allowed_types):
    out, bad = set(), []
    for d in obj.get("defects", []) or []:
        if not isinstance(d, dict) or "ref" not in d or "type" not in d:
            bad.append(d); continue
        typ = str(d["type"]).strip().lower().replace(" ", "_").replace("-", "_")
        if typ not in allowed_types:
            bad.append(d); continue
        out.add((_norm(d["ref"]), typ))
    return out, bad


def score(schema_name: str, reply_text: str, reference: dict) -> dict:
    s = SCHEMAS[schema_name]
    pred, note = extract_json(reply_text)
    res = {"format_ok": False, "correct": False, "score": 0.0, "note": note, "parsed": pred}
    if not isinstance(pred, dict):
        return res
    kind = s["kind"]

    if kind == "defect_list":
        allowed = s["enums"]["type"]
        if "defects" not in pred or not isinstance(pred.get("defects"), list) or "verdict" not in pred:
            res["note"] = "missing defects/verdict"; return res
        p, bad = _defect_set(pred, allowed)
        r, _ = _defect_set(reference, allowed)
        verdict_ok = _norm(pred["verdict"]) == _norm(reference["verdict"])
        tp = len(p & r)
        prec = tp / len(p) if p else (1.0 if not r else 0.0)
        rec = tp / len(r) if r else (1.0 if not p else 0.0)
        f1 = 0.0 if prec + rec == 0 else 2 * prec * rec / (prec + rec)
        res.update(format_ok=not bad, correct=(p == r and verdict_ok and not bad), score=round(f1, 4),
                   verdict_ok=verdict_ok, tp=tp, missed=sorted(r - p), false_alarms=sorted(p - r),
                   invalid_entries=bad)
        return res

    if kind in ("pair_list", "ref_list"):
        lst = s["list"]
        if not isinstance(pred.get(lst), list):
            res["note"] = f"missing list {lst}"; return res

        def items(obj):
            out, bad = set(), []
            for it in obj.get(lst, []) or []:
                if kind == "ref_list":
                    if isinstance(it, (str, int)) and str(it).strip():
                        out.add(_norm(it))
                    else:
                        bad.append(it)
                else:
                    v = str(it.get(s["value"], "")).strip().lower() if isinstance(it, dict) else ""
                    if not isinstance(it, dict) or s["key"] not in it or v not in s["enums"][s["value"]]:
                        bad.append(it); continue
                    out.add((_norm(it[s["key"]]), v))
            return out, bad
        p, bad = items(pred)
        r, _ = items(reference)
        tp = len(p & r)
        prec = tp / len(p) if p else (1.0 if not r else 0.0)
        rec_ = tp / len(r) if r else (1.0 if not p else 0.0)
        f1 = 0.0 if prec + rec_ == 0 else 2 * prec * rec_ / (prec + rec_)
        res.update(format_ok=not bad, correct=(p == r and not bad), score=round(f1, 4), tp=tp,
                   missed=sorted(r - p), false_alarms=sorted(p - r), invalid_entries=bad)
        return res

    field = s["field"]
    if field not in pred:
        res["note"] = f"missing field {field}"; return res
    val, ref = pred[field], reference[field]
    if kind == "enum_field":
        allowed = s["enums"][field]
        ok = _norm(val) in [_norm(a) for a in allowed]
        res.update(format_ok=ok, correct=ok and _norm(val) == _norm(ref))
    elif kind == "bool_field":
        ok = isinstance(val, bool) or str(val).lower() in ("true", "false")
        b = val if isinstance(val, bool) else str(val).lower() == "true"
        res.update(format_ok=ok, correct=ok and b == ref)
    elif kind == "text_field":
        ok = isinstance(val, (str, int)) and str(val).strip() != ""
        res.update(format_ok=ok, correct=ok and _norm(val) == _norm(ref))
    elif kind == "number":
        if isinstance(val, str) and _norm(val) == "CANNOT_DETERMINE":
            res.update(format_ok=True, correct=(ref == "CANNOT_DETERMINE"))
        else:
            try:
                v = float(val)
                ok = math.isfinite(v)
            except (TypeError, ValueError):
                ok, v = False, None
            correct = ok and ref != "CANNOT_DETERMINE" and abs(v - float(ref)) <= s["rel_tol"] * abs(float(ref)) + 1e-9
            res.update(format_ok=ok, correct=bool(correct))
    res["score"] = 1.0 if res["correct"] else 0.0
    return res
