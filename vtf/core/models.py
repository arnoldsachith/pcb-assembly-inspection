"""Model runner: two adapters (OpenRouter and Google Gemini), a content-addressed cache and a budget cap.

- Model names starting with "gemini/" go to the Google Gemini API (key: GEMINI_API_KEY);
  everything else goes to OpenRouter (key: OPENROUTER_API_KEY).
- API keys are read from the environment only; they are never written anywhere.
- Every reply is cached under cache/<sha256>.json keyed by (model, prompt, image bytes, settings), so a re-run
  never pays twice, and judges can re-score everything offline with no key.
- VTF_OFFLINE=1 forbids network calls (cache only).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from pathlib import Path

import requests

API = "https://openrouter.ai/api/v1/chat/completions"
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
SETTINGS = {"temperature": 0, "max_tokens": 16000}
# USD per 1M tokens (input, output incl. thinking), from Google's price list (checked 1 Dec 2026)
GEMINI_PRICES = {"gemini-3.1-flash-lite": (0.25, 1.50), "gemini-3.5-flash-lite": (0.30, 2.50),
                 "gemini-3.8-flash": (0.75, 3.75), "gemini-3.6-flash": (0.75, 3.75),
                 "gemini-3.1-pro-preview": (2.00, 12.00)}
BATCH_DISCOUNT = 0.5          # Gemini batch mode is billed at half the normal price


def parse_gemini(data, name, batch=False):
    """Turn one Gemini GenerateContentResponse (normal or batch) into our cache record."""
    cand = data["candidates"][0]
    text = "".join(pt.get("text", "") for pt in cand.get("content", {}).get("parts", []) if not pt.get("thought"))
    u = data.get("usageMetadata", {})
    tin = u.get("promptTokenCount", 0)
    tout = u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
    pin, pout = GEMINI_PRICES.get(name, (0.0, 0.0))
    cost = (tin * pin + tout * pout) / 1e6 * (BATCH_DISCOUNT if batch else 1.0)
    return {"status": "ok", "reply": text, "finish_reason": cand.get("finishReason"),
            "model_returned": data.get("modelVersion"), "usage": u, "cost_usd": round(cost, 6)}


def cache_key(model, prompt, image_paths, settings):
    h = hashlib.sha256()
    h.update(json.dumps({"model": model, "prompt": prompt, "settings": settings}, sort_keys=True).encode())
    for p in image_paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


class Runner:
    def __init__(self, cache_dir: Path, budget_usd: float = 10.0, settings=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.budget = budget_usd
        self.settings = dict(SETTINGS, **(settings or {}))
        self.offline = os.environ.get("VTF_OFFLINE") == "1"
        self.spent = self._spent_so_far()

    def _spent_so_far(self):
        total = 0.0
        for f in self.cache_dir.glob("*.json"):
            try:
                total += json.loads(f.read_text()).get("cost_usd", 0.0) or 0.0
            except Exception:
                pass
        return total

    def ask(self, model: str, prompt: str, image_paths: list, with_images: bool = True):
        imgs = image_paths if with_images else []
        key = cache_key(model, prompt, imgs, self.settings)
        f = self.cache_dir / f"{key}.json"
        if f.exists():
            rec = json.loads(f.read_text()); rec["cached"] = True
            return rec
        if self.offline:
            return {"status": "not_cached", "reply": "", "model": model}
        if self.spent >= self.budget:
            return {"status": "budget_exhausted", "reply": "", "model": model}
        if model.startswith("gemini/"):
            rec = self._ask_gemini(model, prompt, imgs)
        else:
            rec = self._ask_openrouter(model, prompt, imgs)
        rec["with_images"] = with_images
        if rec["status"] == "ok":
            self.spent += rec.get("cost_usd", 0.0) or 0.0
            f.write_text(json.dumps(rec, indent=1))
        return rec

    # ------------------------------------------------------------------ OpenRouter (OpenAI-compatible)
    def _ask_openrouter(self, model, prompt, imgs):
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            return {"status": "no_api_key", "reply": "", "model": model}
        content = [{"type": "text", "text": prompt}]
        for p in imgs:
            b64 = base64.b64encode(Path(p).read_bytes()).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
        body = {"model": model, "messages": [{"role": "user", "content": content}],
                "usage": {"include": True}, **self.settings}
        rec = {"model": model, "status": "api_error", "reply": ""}
        for attempt in range(3):
            try:
                t0 = time.time()
                r = requests.post(API, headers={"Authorization": f"Bearer {api_key}"}, json=body, timeout=300)
                data = r.json()
                if r.status_code != 200 or "choices" not in data:
                    rec["error"] = str(data)[:500]; time.sleep(2 * (attempt + 1)); continue
                ch = data["choices"][0]
                usage = data.get("usage", {})
                rec.update(status="ok", reply=ch["message"].get("content") or "", finish_reason=ch.get("finish_reason"),
                           model_returned=data.get("model"), usage=usage, cost_usd=usage.get("cost", 0.0),
                           seconds=round(time.time() - t0, 1), settings=self.settings)
                break
            except Exception as e:                       # network hiccup: retry
                rec["error"] = repr(e)[:300]; time.sleep(2 * (attempt + 1))
        return rec

    # ------------------------------------------------------------------ Google Gemini API
    def _ask_gemini(self, model, prompt, imgs):
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            return {"status": "no_api_key", "reply": "", "model": model}
        name = model.split("/", 1)[1]
        parts = [{"text": prompt}]
        for p in imgs:
            parts.append({"inline_data": {"mime_type": "image/png",
                                          "data": base64.b64encode(Path(p).read_bytes()).decode()}})
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": self.settings["temperature"],
                                     "maxOutputTokens": self.settings["max_tokens"]}}
        rec = {"model": model, "status": "api_error", "reply": ""}
        for attempt in range(4):
            try:
                t0 = time.time()
                r = requests.post(GEMINI_API.format(model=name), json=body, timeout=300,
                                  headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
                data = r.json()
                if r.status_code != 200 or not data.get("candidates"):
                    rec["error"] = str(data)[:500]
                    time.sleep((20 if r.status_code == 429 else 2) * (attempt + 1)); continue
                rec.update(parse_gemini(data, name), seconds=round(time.time() - t0, 1), settings=self.settings)
                break
            except Exception as e:
                rec["error"] = repr(e)[:300]; time.sleep(2 * (attempt + 1))
        return rec
