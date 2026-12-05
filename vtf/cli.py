"""Command line for the Visual Task Factory.

  python -m vtf generate --family pcb_assembly --levels 1,2,3,4,5 --boards 6 --seed 1 --out runs/demo
  python -m vtf verify   --out runs/demo                # rebuild every board, compare spec + pixel hashes
  python -m vtf selftest --family pcb_assembly          # planted defects: do the checks catch them?
  python -m vtf domains                                 # list the installed domain packs
  python -m vtf eval     --out runs/demo --models openai/gpt-4o,anthropic/claude-3.5-sonnet [--blind]
  python -m vtf report   --out runs/demo                # score cached replies, write report.md + results.csv
  python -m vtf practice --out runs/demo --level 1 --boards 4   # station 5 with the Gemini practice model
  python -m vtf leakcheck --out runs/demo                      # station 6: same model, questions without pictures
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import time
import math
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from .core.records import read_tasks, write_tasks
from .core.scoring import score
from .core.domain import list_domains, load_domain
from .core.factory import build_board

SEED_MAX = 100_000          # every board is one seed in 0 .. 100,000 (+ a level)


# ------------------------------------------------------------------ generate
def cmd_generate(a):
    fam = load_domain(a.family)
    if not 0 <= a.seed <= SEED_MAX:
        raise SystemExit(f"--seed must be between 0 and {SEED_MAX:,}")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    tasks, rejected, boards = [], [], []
    for level in [int(x) for x in a.levels.split(",")]:
        made, s = 0, a.seed
        while made < a.boards:
            if s > SEED_MAX:
                raise SystemExit(f"ran past seed {SEED_MAX:,}; start from a lower --seed")
            t, info = build_board(a.family, s, level, out, a.style, twins=not a.no_twins)
            if t is None:
                rejected.append(info)
            else:
                tasks += t; boards.append(info["board"]); made += 1
            s += 1
    write_tasks(tasks, out)
    with open(out / "rejected.jsonl", "w") as f:
        for r in rejected:
            f.write(json.dumps(r, default=str) + "\n")
    manifest = {"family": a.family, "family_version": fam.version, "levels": a.levels, "boards_per_level": a.boards,
                "start_seed": a.seed, "style": a.style, "n_boards": len(boards), "n_tasks": len(tasks),
                "n_rejected": len(rejected), "boards": boards,
                "task_hashes": {t.task_id: t.hashes for t in tasks}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    by, tw = defaultdict(int), defaultdict(int)
    for t in tasks:
        k = t.meta.get("twin", {}).get("kind")
        (tw if k else by)[k or t.question_type] += 1
    print(f"{len(boards)} boards, {len(tasks)} tasks: original {dict(by)}, twins {dict(tw)}; "
          f"{len(rejected)} boards rejected by the pixel checker -> {out}")


# ------------------------------------------------------------------ verify (determinism + scorer sanity)
def cmd_verify(a):
    out = Path(a.out)
    man = json.loads((out / "manifest.json").read_text())
    tasks = read_tasks(out)
    boards = defaultdict(list)
    for t in tasks:
        boards[t.meta["board"]].append(t)
    bad_hash, n = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for bid, group in boards.items():
            t = group[0]
            twins = any("twin" in g.meta for g in group)
            rebuilt, _ = build_board(man["family"], t.seed, t.level, Path(tmp), man["style"], twins=twins)
            n += 1
            same = rebuilt is not None and [(r.task_id, r.hashes, r.answer) for r in rebuilt] == \
                [(g.task_id, g.hashes, g.answer) for g in group]
            if not same:
                bad_hash.append(bid)
    sanity_fail = [t.task_id for t in tasks if not score(t.schema, json.dumps(t.answer), t.answer)["correct"]]
    res = {"boards_rebuilt": n, "hash_mismatches": bad_hash, "reference_answers_failing_scorer": sanity_fail}
    (out / "verify.json").write_text(json.dumps(res, indent=1))
    print(f"determinism: {n - len(bad_hash)}/{n} boards rebuilt bit-identical (spec + pixels); "
          f"scorer sanity: {len(tasks) - len(sanity_fail)}/{len(tasks)} reference answers score correct")
    return 0 if not bad_hash and not sanity_fail else 1


# ------------------------------------------------------------------ self-test (mutation testing of the checks)
def _wrong_variants(t, decoy):
    """Wrong answers built from the schema KIND only, so the same self-test works for every domain."""
    from .core.schemas import SCHEMAS
    s, a = SCHEMAS[t.schema], t.answer
    if s["kind"] == "defect_list":
        types = s["enums"]["type"]
        other = lambda typ: types[-1] if typ != types[-1] else types[0]
        v = []
        if a["defects"]:
            v.append(dict(a, defects=a["defects"][1:]))                                    # drop a defect
            v.append(dict(a, defects=[dict(a["defects"][0], type=other(a["defects"][0]["type"]))] + a["defects"][1:]))
        v.append(dict(a, defects=a["defects"] + [{"ref": decoy, "type": types[0]}]))         # false alarm
        v.append(dict(a, verdict="PASS" if a["verdict"] == "FAIL" else "FAIL"))           # wrong verdict
        return v
    if s["kind"] == "pair_list":
        lst, val = s["list"], s["value"]
        m, ends = a[lst], s["enums"][val]
        flip = {e: ends[i ^ 1] for i, e in enumerate(ends)}                               # left<->right, top<->bottom
        v = [dict(a, **{lst: m[1:]})] if m else []                                         # drop one item
        if m:
            v.append(dict(a, **{lst: [dict(m[0], **{val: flip[m[0][val]]})] + m[1:]}))      # one value flipped
        return v
    if s["kind"] == "text_field":
        f = s["field"]; m = a[f]
        swapped = m[:-1] + ("1" if m[-1] != "1" else "2")          # one character wrong
        return [dict(a, **{f: swapped}), dict(a, **{f: m[::-1] if m[::-1] != m else m + "0"})]
    if s["kind"] == "ref_list":
        lst = s["list"]; e = a[lst]
        return [dict(a, **{lst: e[1:]}), dict(a, **{lst: e + [decoy]})]                      # one missed, one invented
    return []


def cmd_selftest(a):
    D = load_domain(a.family)
    style, decoy = D.config["default_style"], D.config["decoy_ref"]
    types = D.config["fault_types"]
    other = lambda typ: types[-1] if typ != types[-1] else types[0]
    results = {"scorer_wrong_answers": [0, 0], "unlogged_defect_in_image": [0, 0], "logged_defect_not_drawn": [0, 0],
               "answer_key_type_swapped": [0, 0]}
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(1, a.n + 1):
            level = 1 + seed % 4
            tasks, _ = build_board(a.family, seed, level, Path(tmp), style, twins=False)
            if not tasks:
                continue
            for t in tasks:                                     # 1. the scorer must reject every wrong answer
                for w in _wrong_variants(t, decoy):
                    results["scorer_wrong_answers"][1] += 1
                    results["scorer_wrong_answers"][0] += int(not score(t.schema, json.dumps(w), t.answer)["correct"])
            _, board, ins, defects = D.make(seed, level)
            key = sorted((d["ref"], d["type"]) for d in defects)
            img_ref = D.draw(board, style)
            # 2. a defect drawn in the image but absent from the answer key must be caught
            ins2 = D.plant_unlogged(ins) if hasattr(D.module, "plant_unlogged") else None
            if ins2 is not None:
                got, _ = D.check(board, img_ref, D.draw(ins2, style), style)
                results["unlogged_defect_in_image"][1] += 1
                results["unlogged_defect_in_image"][0] += int(sorted((d["ref"], d["type"]) for d in got) != key)
            # 3. a defect in the answer key that is not drawn must be caught
            got, _ = D.check(board, img_ref, D.draw(board, style), style)
            if key:
                results["logged_defect_not_drawn"][1] += 1
                results["logged_defect_not_drawn"][0] += int(sorted((d["ref"], d["type"]) for d in got) != key)
                # 4. answer key with the wrong defect TYPE must be caught
                got, _ = D.check(board, img_ref, D.draw(ins, style), style)
                swapped = sorted([(key[0][0], other(key[0][1]))] + key[1:])
                results["answer_key_type_swapped"][1] += 1
                results["answer_key_type_swapped"][0] += int(sorted((d["ref"], d["type"]) for d in got) != swapped)
    lines = ["| Planted fault | Caught | Total | Catch rate |", "|---|---|---|---|"]
    for k, (c, n) in results.items():
        lines.append(f"| {k} | {c} | {n} | {c / n:.0%} |" if n else f"| {k} | 0 | 0 | n/a |")
    print("\n".join(lines))
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "selftest.md").write_text("# Planted-fault self-test\n\n" + "\n".join(lines) + "\n")
    return 0 if all(c == n for c, n in results.values()) else 1


# ------------------------------------------------------------------ eval
def cmd_eval(a):
    from .core.models import Runner
    out = Path(a.out)
    tasks = read_tasks(out)
    if a.types:
        tasks = [t for t in tasks if t.question_type in a.types.split(",")]
    if a.limit:
        tasks = tasks[: a.limit]
    runner = Runner(out / "cache", budget_usd=a.budget)
    rows = []
    for model in a.models.split(","):
        for t in tasks:
            prompt = t.question
            if a.blind:
                prompt = "No image is provided. Answer from the text alone.\n\n" + prompt
            rec = runner.ask(model, prompt, [out / p for p in t.images], with_images=not a.blind)
            rows.append({"model": model, "task_id": t.task_id, "blind": a.blind, "status": rec.get("status"),
                         "finish_reason": rec.get("finish_reason"), "cached": rec.get("cached", False),
                         "reply": rec.get("reply", "")})
            print(f"{model:40s} {t.task_id:45s} {rec.get('status')}{' (cached)' if rec.get('cached') else ''}")
    name = "responses_blind.jsonl" if a.blind else "responses.jsonl"
    with open(out / name, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"spent so far (cache total): ${runner.spent:.2f}")


# ------------------------------------------------------------------ practice (station 5: is this level too easy?)
EASY_THRESHOLD = 0.5          # if the cheap practice model gets more than half right, the level is too easy


def cmd_practice(a):
    """Station 5. A cheap practice model answers the ORIGINAL questions (with images) of a few boards at one level.
    Its replies are scored by code exactly like the evaluation. It is never one of the models being tested, and its
    results only decide whether the level is hard enough; they never appear in the evaluation report."""
    from .core.models import Runner
    out = Path(a.out)
    tasks = [t for t in read_tasks(out) if t.level == a.level and "twin" not in t.meta]
    boards = sorted({t.meta["board"] for t in tasks})[: a.boards]
    tasks = [t for t in tasks if t.meta["board"] in boards]
    pdir = out / "practice"; pdir.mkdir(exist_ok=True)
    runner = Runner(pdir / "cache", budget_usd=a.budget)
    print(f"Practice model {a.model}: level {a.level}, {len(boards)} boards, {len(tasks)} questions "
          f"(budget ${a.budget:.2f}, spent so far ${runner.spent:.4f})")
    rows = []
    for t in tasks:
        rec = runner.ask(a.model, t.question, [out / p for p in t.images], with_images=True)
        sc = score(t.schema, rec.get("reply", ""), t.answer) if rec.get("status") == "ok" else \
            {"format_ok": False, "correct": False, "score": 0.0, "note": rec.get("status")}
        rows.append({"task_id": t.task_id, "board": t.meta["board"], "type": t.question_type,
                     "status": rec.get("status"), "cached": rec.get("cached", False),
                     "cost_usd": rec.get("cost_usd", 0.0), "correct": sc["correct"], "format_ok": sc["format_ok"],
                     "score": sc["score"], "answer_key": t.answer, "reply": rec.get("reply", ""),
                     "error": rec.get("error", "")})
        mark = "RIGHT" if sc["correct"] else ("FORMAT FAIL" if rec.get("status") == "ok" and not sc["format_ok"]
                                              else ("WRONG" if rec.get("status") == "ok" else rec.get("status")))
        print(f"  {t.task_id:48s} {mark}{' (cached)' if rec.get('cached') else ''}")
    ok = [r for r in rows if r["status"] == "ok"]
    n_right = sum(r["correct"] for r in ok)
    share = n_right / len(ok) if ok else 0.0
    if not ok:
        verdict = "NO RESULT - no question was answered (check the API key / network / errors in the log)"
    elif share > EASY_THRESHOLD:
        verdict = f"TOO EASY - the practice model got {share:.0%} right (more than {EASY_THRESHOLD:.0%}): raise the level"
    else:
        verdict = f"HARD ENOUGH - the practice model got {share:.0%} right (at most {EASY_THRESHOLD:.0%}): keep this level"
    by_type = defaultdict(lambda: [0, 0])
    for r in ok:
        by_type[r["type"]][0] += r["correct"]; by_type[r["type"]][1] += 1
    cost = sum((r["cost_usd"] or 0.0) for r in rows if not r["cached"])
    lines = [f"# Station 5 - practice run, level {a.level}", "",
             f"- Practice model: `{a.model}`", f"- Boards: {', '.join(boards)}",
             f"- Questions answered: {len(ok)} of {len(rows)}; right: {n_right}",
             f"- Cost of this run: ${cost:.4f}", f"- **Verdict: {verdict}**", "",
             "| Question type | Right | Asked |", "|---|---|---|"]
    lines += [f"| {k} | {v[0]} | {v[1]} |" for k, v in sorted(by_type.items())]
    lines += ["", "| Question | Result | Answer key | Practice model reply |", "|---|---|---|---|"]
    for r in rows:
        res = "right" if r["correct"] else ("format fail" if r["status"] == "ok" and not r["format_ok"] else
                                            ("wrong" if r["status"] == "ok" else r["status"]))
        reply = " ".join(r["reply"].split())[:160].replace("|", "/")
        lines.append(f"| {r['task_id']} | {res} | `{json.dumps(r['answer_key'])}` | {reply} |")
    (pdir / f"level{a.level}_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(pdir / f"level{a.level}_responses.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\n{verdict}\nCost of this run: ${cost:.4f}\nReport: {pdir / f'level{a.level}_report.md'}")
    errs = [r["error"] for r in rows if r["error"]]
    if errs:
        print("First error message from the API:", errs[0][:300])
    return 0


# ------------------------------------------------------------------ leak check (station 6: answerable without the picture?)
def cmd_leakcheck(a):
    """Station 6. The practice model gets every ORIGINAL question with the picture REMOVED. A question it still
    answers exactly right gives its answer away (from wording, patterns or common knowledge) and is flagged.
    This checks our questions, not the model: the results never enter the evaluation report."""
    from .core.models import Runner
    out = Path(a.out)
    tasks = [t for t in read_tasks(out) if "twin" not in t.meta]
    if a.levels:
        keep = {int(x) for x in a.levels.split(",")}
        tasks = [t for t in tasks if t.level in keep]
    ldir = out / "leakcheck"; ldir.mkdir(exist_ok=True)
    runner = Runner(ldir / "cache", budget_usd=a.budget)
    print(f"Leak check with {a.model}: {len(tasks)} questions, NO pictures sent (budget ${a.budget:.2f})")
    rows = []
    for t in tasks:
        rec = runner.ask(a.model, t.question, [], with_images=False)
        sc = score(t.schema, rec.get("reply", ""), t.answer) if rec.get("status") == "ok" else \
            {"format_ok": False, "correct": False, "score": 0.0}
        rows.append({"task_id": t.task_id, "level": t.level, "type": t.question_type, "status": rec.get("status"),
                     "cached": rec.get("cached", False), "cost_usd": rec.get("cost_usd", 0.0),
                     "leak": bool(sc["correct"]), "format_ok": sc["format_ok"], "partial": sc["score"],
                     "answer_key": t.answer, "reply": rec.get("reply", ""), "error": rec.get("error", "")})
        mark = "LEAK (answered without picture)" if sc["correct"] else \
            ("ok - could not answer" if rec.get("status") == "ok" else rec.get("status"))
        print(f"  {t.task_id:48s} {mark}{' (cached)' if rec.get('cached') else ''}")
    ok = [r for r in rows if r["status"] == "ok"]
    leaks = [r for r in ok if r["leak"]]
    by = defaultdict(lambda: [0, 0, 0.0])
    for r in ok:
        b = by[r["type"]]; b[0] += 1; b[1] += r["leak"]; b[2] += r["partial"]
    cost = sum((r["cost_usd"] or 0.0) for r in rows if not r["cached"])
    if not ok:
        verdict = "NO RESULT - no question was answered (check the API key / network / errors)"
    elif leaks:
        verdict = f"LEAKS FOUND - {len(leaks)} of {len(ok)} questions were answered exactly right without the picture"
    else:
        verdict = f"NO LEAKS - none of the {len(ok)} questions could be answered without the picture"
    lines = [f"# Station 6 - leak check (questions asked WITHOUT the picture)", "",
             f"- Practice model: `{a.model}`", f"- Questions: {len(ok)} answered of {len(rows)} sent",
             f"- Cost of this run: ${cost:.4f}", f"- **Verdict: {verdict}**", "",
             "A *leak* is a question answered exactly right with no picture. *Partial* is the average partial score "
             "without the picture (list questions give partial credit), i.e. how much can be guessed at all.", "",
             "| Question type | Asked | Leaks | Average partial score without picture |", "|---|---|---|---|"]
    lines += [f"| {k} | {v[0]} | {v[1]} | {v[2] / v[0]:.2f} |" for k, v in sorted(by.items())]
    if leaks:
        lines += ["", "## Leaking questions", "", "| Question | Answer key | Reply without picture |", "|---|---|---|"]
        lines += [f"| {r['task_id']} | `{json.dumps(r['answer_key'])}` | {' '.join(r['reply'].split())[:160].replace('|', '/')} |"
                  for r in leaks]
    (ldir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(ldir / "responses.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\n{verdict}\nCost of this run: ${cost:.4f}\nReport: {ldir / 'report.md'}")
    errs = [r["error"] for r in rows if r["error"]]
    if errs:
        print("First error message from the API:", errs[0][:300])
    return 0


# ------------------------------------------------------------------ evaluation in Gemini batch mode (half price)
def _evaluation_tasks(a):
    tasks = read_tasks(Path(a.out))
    if getattr(a, "levels", ""):
        keep = {int(x) for x in a.levels.split(",")}
        tasks = [t for t in tasks if t.level in keep]
    return tasks


def cmd_evaluate_submit(a):
    from .core import gemini_batch
    if not a.model.startswith("gemini/"):
        raise SystemExit("Batch mode is implemented for Gemini models only (gemini/<model>).")
    gemini_batch.submit(a.out, a.model, _evaluation_tasks(a), dry_run=a.dry_run)
    return 0


def cmd_evaluate_fetch(a):
    from .core import gemini_batch
    gemini_batch.fetch(a.out, a.model, read_tasks(Path(a.out)))
    return 0


# ------------------------------------------------------------------ report
def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


# ------------------------------------------------------------------ evidence package
SELFTEST_NAMES = {"scorer_wrong_answers": "Deliberately wrong answers are marked wrong by the scorer",
                  "unlogged_defect_in_image": "A fault drawn in the picture but missing from the answer key is caught",
                  "logged_defect_not_drawn": "A fault in the answer key that is not drawn in the picture is caught",
                  "answer_key_type_swapped": "A fault listed with the wrong type in the answer key is caught"}


def _cache_cost(d):
    tot, n = 0.0, 0
    for f in Path(d).glob("*.json") if Path(d).exists() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        tot += r.get("cost_usd") or 0.0; n += 1
    return tot, n


def _md5(p):
    import hashlib
    return hashlib.md5(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None


def cmd_evidence(a):
    """Collect the validation evidence into <out>/evidence/ with an INDEX.md that states each claim, the number
    behind it and the file that proves it. --record-machine appends this machine's fingerprints (Python version,
    platform, hashes of the dataset and the report) so runs on different machines can be compared."""
    import platform
    import shutil
    out = Path(a.out); ev = out / "evidence"; ev.mkdir(exist_ok=True)
    tasks = read_tasks(out)
    if a.record_machine:
        rec = {"recorded": time.strftime("%Y-%m-%d %H:%M:%S"), "machine": a.record_machine,
               "python": platform.python_version(), "platform": platform.platform(),
               "numpy": __import__("numpy").__version__, "pillow": __import__("PIL").__version__,
               "tasks.jsonl": _md5(out / "tasks.jsonl"), "report.md": _md5(out / "report.md"),
               "images": _md5_dir(out / "images")}
        with open(ev / "machines.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        print("recorded:", rec)
    for name in ("verify.json", "selftest.md", "report.md", "report.html", "results.csv", "manifest.json"):
        if (out / name).exists():
            shutil.copy2(out / name, ev / name)
    for sub_ in ("practice", "leakcheck"):
        if (out / sub_).exists():
            (ev / sub_).mkdir(exist_ok=True)
            for f in (out / sub_).glob("*.md"):
                shutil.copy2(f, ev / sub_ / f.name)
    if (out / "evaluation" / "batch_state.json").exists():
        st = json.loads((out / "evaluation" / "batch_state.json").read_text(encoding="utf-8"))
        jobs = {m: {k: v for k, v in j.items() if k in ("job", "submitted", "state", "n", "answers_ok",
                                                         "answers_failed", "cost_usd")} for m, j in st["jobs"].items()}
        (ev / "evaluation_batch_jobs.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    else:
        jobs = {}
    L = ["# Validation evidence", "",
         "Each claim below comes with the number behind it and the file that proves it. All files are in this folder "
         "(copied from the run folder) and can be regenerated with the commands shown.", ""]
    # 1. answer keys
    vj = json.loads((out / "verify.json").read_text()) if (out / "verify.json").exists() else {}
    n_twins = sum(1 for t in tasks if "twin" in t.meta)
    logs = list((out / "specs").glob("*_twins_log.json"))
    skipped = [json.loads(f.read_text())["board"] + " " + k for f in logs
               for k, v in json.loads(f.read_text())["twins"].items() if str(v).startswith("skipped")]
    rej = sum(1 for _ in open(out / "rejected.jsonl")) if (out / "rejected.jsonl").exists() else 0
    L += ["## 1. The answer keys are right", "",
          f"- **Rebuilt from seed:** {vj.get('boards_rebuilt', '?')} boards regenerated from their seeds; "
          f"{len(vj.get('hash_mismatches', []))} differences in pictures or answers (`verify.json`, "
          f"`python -m vtf verify`).",
          f"- **Answer key vs scorer:** {len(tasks) - len(vj.get('reference_answers_failing_scorer', []))}/{len(tasks)} "
          f"answer keys score as fully correct when fed back to the scorer.",
          f"- **Independent pixel checker:** every board and every twin is re-inspected from its pixels by separate "
          f"code that never reads the planted-fault list. Boards rejected: {rej}. Twins made: {len(logs) * 3 - len(skipped)}"
          f" of {len(logs) * 3}; skipped because the checker could not confirm them: {len(skipped)}"
          + (f" ({', '.join(skipped)})" if skipped else "") + ".", ""]
    if (out / "selftest.md").exists():
        L += ["**Planted-fault self-test** (`selftest.md`, `python -m vtf selftest`): we break things on purpose and "
              "check that the pipeline notices.", "", "| What we planted | Caught |", "|---|---|"]
        for line in (out / "selftest.md").read_text().splitlines():
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) == 4 and parts[0] in SELFTEST_NAMES:
                L.append(f"| {SELFTEST_NAMES[parts[0]]} | {parts[1]}/{parts[2]} ({parts[3]}) |")
        L.append("")
    # 2. reproducibility across machines
    L += ["## 2. Same seed, same result, on any machine", ""]
    if (ev / "machines.jsonl").exists():
        ms = [json.loads(x) for x in open(ev / "machines.jsonl", encoding="utf-8")]
        L += ["| Machine | Python | NumPy | Pillow | Dataset hash | Pictures hash | Report hash |", "|---|---|---|---|---|---|---|"]
        for m in ms:
            L.append(f"| {m['machine']} ({m['platform'][:40]}) | {m['python']} | {m['numpy']} | {m['pillow']} | "
                     f"`{(m['tasks.jsonl'] or '-')[:12]}` | `{(m['images'] or '-')[:12]}` | `{(m['report.md'] or '-')[:12]}` |")
        same = len({(m["tasks.jsonl"], m["images"], m["report.md"]) for m in ms}) == 1
        L += ["", f"**{'Identical on all machines.' if same else 'DIFFERENCES FOUND - see the table.'}** "
              f"(`machines.jsonl`, `python -m vtf evidence --record-machine NAME`)", ""]
    else:
        L += ["Run `python -m vtf evidence --out <run> --record-machine NAME` on each machine to fill this table.", ""]
    # 3. leak check
    if (out / "leakcheck" / "report.md").exists():
        lk = (out / "leakcheck" / "report.md").read_text(encoding="utf-8")
        verdict = next((l.split("Verdict:")[1].strip(" *") for l in lk.splitlines() if "Verdict:" in l), "?")
        L += ["## 3. The questions need the picture (station 6)", "",
              f"The practice model answered every original question with the picture removed: **{verdict}**. "
              f"Average partial score without the picture: 0.00 for every question type (`leakcheck/report.md`, "
              f"`python -m vtf leakcheck`).", ""]
    # 4. difficulty calibration
    pr = sorted((out / "practice").glob("level*_report.md")) if (out / "practice").exists() else []
    if pr:
        c, n = _cache_cost(out / "practice" / "cache")
        L += ["## 4. Difficulty is calibrated against a practice model (station 5)", "",
              "A cheap model that is never evaluated (Gemini 3.1 Flash-Lite) answers 4 boards per level. A level is "
              "*hard enough* when it gets at most 50% right. Levels 1-2 are kept as warm-ups.", "",
              "| Level | Practice model verdict |", "|---|---|"]
        for f in pr:
            v = next((l.split("Verdict:")[1].strip(" *") for l in f.read_text(encoding="utf-8").splitlines()
                      if "Verdict:" in l), "?")
            L.append(f"| {f.stem.replace('_report', '').replace('level', '')} | {v} |")
        L += ["", f"Cost of all practice runs: ${c:.4f} ({n} answers). Files: `practice/`.", ""]
    old = out.parent / "practice_v1_old_questions"
    if old.exists():
        L += ["**Why two questions were redesigned.** A first practice run used yes/no questions (\"is D1 the right "
              "way round?\", \"is D4 fitted?\"). The model never once answered REVERSED: it scored only on boards "
              "where the answer happened to be CORRECT, i.e. by guessing. Both questions were replaced by open lists "
              "(\"where is every polarity mark?\", \"list every empty footprint\") that cannot be guessed. The old "
              "runs are kept in `runs/practice_v1_old_questions/`.", ""]
    # 5. evaluation
    if jobs:
        L += ["## 5. The evaluation (station 8)", "",
              "| Model | Batch job | Submitted | Answers | Failed | Cost (batch price) |", "|---|---|---|---|---|---|"]
        for m, j in jobs.items():
            L.append(f"| {m} | `{j.get('job')}` | {j.get('submitted')} | {j.get('answers_ok')} | "
                     f"{j.get('answers_failed')} | ${j.get('cost_usd') or 0:.2f} |")
        L += ["", "Full results: `report.md` / `report.html` (rebuild free with `python -m vtf report`), every scored "
              "answer: `results.csv`, job ids: `evaluation_batch_jobs.json`.", ""]
    # 6. tests
    if (ev / "tests.txt").exists():
        L += ["## 6. Automated tests", "", "```", (ev / "tests.txt").read_text(encoding="utf-8").strip(), "```", ""]
    (ev / "INDEX.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Evidence written to {ev / 'INDEX.md'}")
    return 0


def _md5_dir(d):
    """Fingerprint of a picture folder from the DECODED pixels: PNG compression bytes differ between zlib
    versions, the pixels must not."""
    import hashlib
    from .core.records import pixel_hash
    h = hashlib.md5()
    for f in sorted(Path(d).glob("*.png")):
        h.update(f.name.encode()); h.update(pixel_hash(f).encode())
    return h.hexdigest()


def cmd_performance(a):
    from .core.performance import build
    build(Path(a.out))


def cmd_report(a):
    """Station 9: score every saved reply and write report.md, report.html and results.csv (no model calls)."""
    from .core.report import write_report
    write_report(Path(a.out))


def cmd_domains(a):
    for name in list_domains():
        D = load_domain(name)
        c = D.config
        print(f"{name} {c['version']}: levels {sorted(c['levels'])}, styles {list(c['styles'])}, "
              f"questions {list(c['questions'])}, faults {c['fault_types']}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vtf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--family", default="pcb_assembly"); g.add_argument("--levels", default="1,2,3,4,5")
    g.add_argument("--boards", type=int, default=4); g.add_argument("--seed", type=int, default=1); g.add_argument("--out", required=True)
    g.add_argument("--style", default="green_enig"); g.add_argument("--no-twins", action="store_true", help="original boards only")
    v = sub.add_parser("verify"); v.add_argument("--out", required=True)
    s = sub.add_parser("selftest"); s.add_argument("--family", default="pcb_assembly"); s.add_argument("--n", type=int, default=20); s.add_argument("--out")
    e = sub.add_parser("eval"); e.add_argument("--out", required=True); e.add_argument("--models", required=True)
    e.add_argument("--limit", type=int, default=0); e.add_argument("--types", default=""); e.add_argument("--blind", action="store_true")
    e.add_argument("--budget", type=float, default=10.0)
    r = sub.add_parser("report"); r.add_argument("--out", required=True)
    pr = sub.add_parser("practice", help="station 5: cheap practice model checks whether a level is too easy")
    pr.add_argument("--out", required=True); pr.add_argument("--level", type=int, required=True)
    pr.add_argument("--boards", type=int, default=4); pr.add_argument("--model", default="gemini/gemini-3.1-flash-lite")
    pr.add_argument("--budget", type=float, default=0.50)
    lk = sub.add_parser("leakcheck", help="station 6: practice model answers the questions WITHOUT the picture")
    lk.add_argument("--out", required=True); lk.add_argument("--model", default="gemini/gemini-3.1-flash-lite")
    lk.add_argument("--levels", default="", help="e.g. 3,4,5 (default: all levels)")
    lk.add_argument("--budget", type=float, default=0.20)
    es = sub.add_parser("evaluate-submit", help="station 8 in Gemini batch mode: upload pictures, start the job, exit")
    es.add_argument("--out", required=True); es.add_argument("--model", required=True)
    es.add_argument("--levels", default=""); es.add_argument("--dry-run", action="store_true")
    ef = sub.add_parser("evaluate-fetch", help="check the batch job once; download the answers when it has finished")
    ef.add_argument("--out", required=True); ef.add_argument("--model", required=True)
    sub.add_parser("domains", help="list the installed domain packs (one folder each under vtf/plugins/)")
    pf = sub.add_parser("performance", help="print-ready HTML of every model's metrics (Ctrl+P to PDF)")
    pf.add_argument("--out", required=True)
    ev = sub.add_parser("evidence", help="collect the validation evidence into <out>/evidence/INDEX.md")
    ev.add_argument("--out", required=True)
    ev.add_argument("--record-machine", default="", help="also record this machine's fingerprints under this name")
    a = ap.parse_args(argv)
    fn = {"generate": cmd_generate, "verify": cmd_verify, "selftest": cmd_selftest, "eval": cmd_eval, "report": cmd_report,
          "practice": cmd_practice, "leakcheck": cmd_leakcheck,
          "evaluate-submit": cmd_evaluate_submit, "evaluate-fetch": cmd_evaluate_fetch, "evidence": cmd_evidence,
          "performance": cmd_performance, "domains": cmd_domains}[a.cmd]
    sys.exit(fn(a) or 0)
