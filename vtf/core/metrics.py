"""Precision / recall / F1 / accuracy per model and question type (used by the report and the performance report).

For list answers (find every fault, polarity marks, empty footprints) every listed item is one prediction:
  true positive  = an item that is in the answer key            precision = TP / (TP + FP)
  false positive = an item the model listed that is not in it   recall    = TP / (TP + FN)
  false negative = an item in the key that the model left out   F1        = 2PR / (P + R)
Counts are summed over all questions first (micro-average), so a board with many items weighs more.
Accuracy = share of questions answered exactly right (the whole list, or the single value).
"""
from __future__ import annotations

from collections import defaultdict

from .schemas import SCHEMAS

SET_KINDS = ("defect_list", "pair_list", "ref_list")


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def _n_ref(row):
    s = SCHEMAS[row["schema"]]
    if s["kind"] == "defect_list":
        return len(row["answer"]["defects"])
    if s["kind"] in ("pair_list", "ref_list"):
        return len(row["answer"][s["list"]])
    return 0


def table(rows, models, types, keep=lambda r: not r["twin"]):
    """{(model, type|'ALL'): dict(n, acc, tp, fp, fn, P, R, F1, set)}"""
    out = {}
    for m in models:
        allr = [r for r in rows if r["model"] == m and keep(r)]
        for q in list(types) + ["ALL"]:
            rr = allr if q == "ALL" else [r for r in allr if r["type"] == q]
            if not rr:
                continue
            d = {"n": len(rr), "correct": sum(r["correct"] for r in rr)}
            d["acc"] = d["correct"] / d["n"]
            setrows = [r for r in rr if SCHEMAS[r["schema"]]["kind"] in SET_KINDS]
            if setrows and q != "ALL":
                tp = sum(r["tp"] for r in setrows)
                fn = sum(len(r["missed"]) for r in setrows)
                fp = sum(len(r["false_alarms"]) for r in setrows)
                d.update(set=True, tp=tp, fp=fp, fn=fn)
                d["P"], d["R"], d["F1"] = prf(tp, fp, fn)
            else:
                d["set"] = False
            out[(m, q)] = d
    return out


def defect_location_prf(rows, model, keep=lambda r: not r["twin"]):
    """Fault finding ignoring the fault type: did the model point at the right parts?"""
    tp = fp = fn = 0
    vok = vn = 0
    for r in rows:
        if r["model"] != model or r["schema"] != "defect_list" or not keep(r):
            continue
        key = {str(d["ref"]).strip().upper() for d in r["answer"]["defects"]}
        pred = set()
        if isinstance(r["parsed"], dict):
            for d in r["parsed"].get("defects", []) or []:
                if isinstance(d, dict) and d.get("ref"):
                    pred.add(str(d["ref"]).strip().upper())
            vn += 1
            vok += str(r["parsed"].get("verdict", "")).strip().upper() == r["answer"]["verdict"]
        tp += len(pred & key); fp += len(pred - key); fn += len(key - pred)
    p, rr, f = prf(tp, fp, fn)
    return {"tp": tp, "fp": fp, "fn": fn, "P": p, "R": rr, "F1": f, "verdict_acc": vok / vn if vn else 0.0, "n": vn}
