"""Gemini batch mode for the evaluation (half price, results usually within 24 h).

  python -m vtf evaluate-submit --out runs/demo --model gemini/gemini-3.5-flash-lite
      1. uploads each picture ONCE to Google's file storage (pictures are reused by several questions)
      2. writes one JSONL line per question; the line points to the uploaded pictures instead of carrying them
      3. uploads that JSONL file and starts the batch job
      4. saves the job id in <out>/evaluation/batch_state.json and exits  (nothing has to keep running)

  python -m vtf evaluate-fetch --out runs/demo --model gemini/gemini-3.5-flash-lite
      checks the job ONCE. Still running -> says so. Finished -> downloads the answers, stores each one in the
      same cache the normal evaluation uses (<out>/cache) and appends it to <out>/responses.jsonl, so
      `python -m vtf report` works exactly as after a normal run.

Questions whose answer is already in the cache are not sent again. The request is identical to normal mode
(same prompt, same pictures, same settings), so the cache key is identical too.
The API key is read from GEMINI_API_KEY only and never written anywhere.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests

from .models import SETTINGS, cache_key, parse_gemini

BASE = "https://generativelanguage.googleapis.com"
UPLOAD_MAX_AGE_H = 40          # Google keeps uploaded files about 48 h; re-upload older ones


def _key():
    k = os.environ.get("GEMINI_API_KEY")
    if not k:
        raise SystemExit("GEMINI_API_KEY is not set (in CMD: set GEMINI_API_KEY=...)")
    return k


def _check(r, what):
    if r.status_code >= 300:
        raise SystemExit(f"{what} failed: HTTP {r.status_code}: {r.text[:500]}")
    return r


def upload_file(path: Path, mime: str, display: str) -> dict:
    """Resumable upload to the Gemini File API; returns {'name': 'files/..', 'uri': 'https://..'}."""
    data = Path(path).read_bytes()
    r = _check(requests.post(f"{BASE}/upload/v1beta/files", timeout=120, json={"file": {"display_name": display}},
                             headers={"x-goog-api-key": _key(), "X-Goog-Upload-Protocol": "resumable",
                                      "X-Goog-Upload-Command": "start",
                                      "X-Goog-Upload-Header-Content-Length": str(len(data)),
                                      "X-Goog-Upload-Header-Content-Type": mime,
                                      "Content-Type": "application/json"}), f"upload start {display}")
    url = r.headers.get("x-goog-upload-url") or r.headers.get("X-Goog-Upload-URL")
    if not url:
        raise SystemExit(f"upload start {display}: no upload URL in the reply headers")
    r = _check(requests.post(url, data=data, timeout=300,
                             headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                                      "Content-Length": str(len(data))}), f"upload {display}")
    f = r.json()["file"]
    return {"name": f["name"], "uri": f.get("uri", f"{BASE}/v1beta/{f['name']}")}


def _find(obj, names):
    """Depth-first search for the first key in `names` (Google's docs show these fields at different paths)."""
    if isinstance(obj, dict):
        for n in names:
            if n in obj and isinstance(obj[n], str):
                return obj[n]
        for v in obj.values():
            hit = _find(v, names)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find(v, names)
            if hit:
                return hit
    return None


def _find_obj(obj, name):
    """First dict stored under key `name` anywhere in obj."""
    if isinstance(obj, dict):
        if isinstance(obj.get(name), dict):
            return obj[name]
        for v in obj.values():
            hit = _find_obj(v, name)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find_obj(v, name)
            if hit is not None:
                return hit
    return None


def _state_path(out):
    return Path(out) / "evaluation" / "batch_state.json"


def _load(out):
    f = _state_path(out)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"uploads": {}, "jobs": {}}


def _save(out, st):
    f = _state_path(out)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st, indent=1), encoding="utf-8")


def submit(out, model, tasks, dry_run=False):
    out = Path(out)
    name = model.split("/", 1)[1]
    st = _load(out)
    if model in st["jobs"] and st["jobs"][model].get("state") not in ("JOB_STATE_FAILED", "JOB_STATE_CANCELLED",
                                                                       "JOB_STATE_EXPIRED", "fetched"):
        raise SystemExit(f"A batch for {model} is already open: {st['jobs'][model]['job']}. "
                         f"Run evaluate-fetch first.")
    cache = out / "cache"
    todo, keys = [], {}
    for t in tasks:
        imgs = [out / p for p in t.images]
        k = cache_key(model, t.question, imgs, SETTINGS)
        if (cache / f"{k}.json").exists():
            continue                                   # already answered earlier: don't pay twice
        todo.append((t, imgs, k)); keys[k] = t.task_id
    print(f"{model}: {len(tasks)} questions, {len(tasks) - len(todo)} already answered, {len(todo)} to send")
    if not todo:
        return
    pics = sorted({p for t in todo for p in t[0].images})
    print(f"{len(pics)} different pictures used by these questions")
    if dry_run:
        print("DRY RUN: nothing uploaded, no job started.")
        return
    now = time.time()
    for i, rel in enumerate(pics, 1):
        up = st["uploads"].get(rel)
        if up and now - up["t"] < UPLOAD_MAX_AGE_H * 3600:
            continue
        info = upload_file(out / rel, "image/png", rel.replace("/", "_"))
        st["uploads"][rel] = dict(info, t=now)
        _save(out, st)                                 # save after each upload so a crash loses nothing
        print(f"  uploaded picture {i}/{len(pics)}: {rel}")
    lines = []
    for t, imgs, k in todo:
        parts = [{"text": t.question}] + [{"file_data": {"mime_type": "image/png",
                                                          "file_uri": st["uploads"][p]["uri"]}} for p in t.images]
        lines.append(json.dumps({"key": k, "request": {
            "contents": [{"role": "user", "parts": parts}],
            "generation_config": {"temperature": SETTINGS["temperature"],
                                  "max_output_tokens": SETTINGS["max_tokens"]}}}))
    slug = name.replace(".", "_")
    jf = out / "evaluation" / f"{slug}_input.jsonl"
    jf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    inp = upload_file(jf, "application/jsonl", jf.name)
    r = _check(requests.post(f"{BASE}/v1beta/models/{name}:batchGenerateContent", timeout=120,
                             headers={"x-goog-api-key": _key(), "Content-Type": "application/json"},
                             json={"batch": {"display_name": f"vtf-evaluation-{slug}",
                                             "input_config": {"file_name": inp["name"]}}}), "create batch")
    data = r.json()
    job = data.get("name") or _find(data, ["name"])
    st["jobs"][model] = {"job": job, "submitted": time.strftime("%Y-%m-%d %H:%M:%S"), "n": len(todo),
                         "input_file": inp["name"], "keys": keys, "state": "submitted", "create_reply": data}
    _save(out, st)
    print(f"\nSubmitted {len(todo)} questions. Batch job: {job}\n"
          f"Check later with:  python -m vtf evaluate-fetch --out {out.as_posix()} --model {model}")


def fetch(out, model, tasks):
    out = Path(out)
    st = _load(out)
    if model not in st["jobs"]:
        raise SystemExit(f"No batch job recorded for {model}. Run evaluate-submit first.")
    j = st["jobs"][model]
    r = _check(requests.get(f"{BASE}/v1beta/{j['job']}", timeout=60, headers={"x-goog-api-key": _key()}),
               "get batch status")
    data = r.json()
    (out / "evaluation" / "last_status.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    state = _find(data, ["state"]) or "UNKNOWN"
    state = state.replace("BATCH_STATE_", "JOB_STATE_")
    j["state"] = state; j["checked"] = time.strftime("%Y-%m-%d %H:%M:%S"); _save(out, st)
    print(f"Batch {j['job']} for {model}: {state} (submitted {j['submitted']})")
    if state in ("JOB_STATE_PENDING", "JOB_STATE_RUNNING", "UNKNOWN"):
        print("Not finished yet - run the same command again later." +
              ("  (state not recognised: see evaluation/last_status.json)" if state == "UNKNOWN" else ""))
        return
    if state != "JOB_STATE_SUCCEEDED":
        print("The job did not succeed; details in evaluation/last_status.json. You can submit again.")
        return
    res = _find(data, ["responsesFile", "responses_file"])
    if not res:                                        # some replies put it under dest/output as fileName
        for box in ("dest", "output"):
            sub = _find_obj(data, box)
            res = res or _find(sub, ["fileName", "file_name"])
    if not res:
        raise SystemExit("Finished, but no results file name found: see evaluation/last_status.json")
    r = _check(requests.get(f"{BASE}/download/v1beta/{res}:download", params={"alt": "media"}, timeout=300,
                            headers={"x-goog-api-key": _key()}), "download results")
    raw = out / "evaluation" / f"{model.split('/', 1)[1].replace('.', '_')}_results.jsonl"
    raw.write_bytes(r.content)
    by_id = {t.task_id: t for t in tasks}
    cache = out / "cache"; cache.mkdir(exist_ok=True)
    name = model.split("/", 1)[1]
    n_ok = n_err = 0; cost = 0.0; rows = []
    for line in r.content.decode("utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        k = item.get("key") or _find(item, ["key"])
        tid = j["keys"].get(k)
        if tid is None:
            continue
        resp = item.get("response")
        if resp and resp.get("candidates"):
            rec = dict(parse_gemini(resp, name, batch=True), model=model, with_images=True, settings=SETTINGS,
                       mode="batch", batch_job=j["job"])
            (cache / f"{k}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
            n_ok += 1; cost += rec["cost_usd"]
        else:
            rec = {"status": "api_error", "reply": "", "error": str(item.get("error") or item)[:500]}
            n_err += 1
        rows.append({"model": model, "task_id": tid, "blind": False, "status": rec["status"],
                     "finish_reason": rec.get("finish_reason"), "cached": False, "reply": rec.get("reply", ""),
                     "mode": "batch"})
    with open(out / "responses.jsonl", "a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    j["state"] = "fetched"; j["answers_ok"] = n_ok; j["answers_failed"] = n_err; j["cost_usd"] = round(cost, 4)
    _save(out, st)
    print(f"Downloaded {n_ok} answers ({n_err} failed) for {model}. Cost (batch price): ${cost:.4f}\n"
          f"Next:  python -m vtf report --out {out.as_posix()}")
