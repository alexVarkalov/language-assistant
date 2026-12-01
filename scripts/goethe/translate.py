"""
External calls of the Goethe build, each behind a disk cache so a rebuild repeats no paid call:

- `DeeplCache`: German example sentences → Russian (DeepL, the same key/plan as the bots).
- `LlmClient`: one JSON request per lemma, to a configurable provider:
    GOETHE_LLM_PROVIDER = openrouter (default) | openai   (any OpenAI-compatible endpoint, e.g. a local
                                                            llama.cpp/Ollama/LM Studio server)
                        | anthropic                       (the Anthropic API via the official SDK)
    GOETHE_LLM_MODEL    = e.g. anthropic/claude-sonnet-5.5 (OpenRouter), claude-sonnet-5-5 (Anthropic)
    GOETHE_LLM_BASE_URL = for `openai`, e.g. http://localhost:11434/v1
    GOETHE_LLM_BUDGET_USD = hard stop for paid providers (default 9.5)
  Keys: OPENROUTER_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY (optional for local servers).

Caches live in data/goethe/cache/ (gitignored with the rest of data/).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path

import httpx

CACHE_DIR = Path("data/goethe/cache")


def load_env() -> None:
    """Keys (DEEPL_API_KEY, OPENROUTER_API_KEY, ...) from the repo's .env; real env vars win."""
    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, _, value = line.partition("=")
                os.environ.setdefault(name.strip(), value.strip())


class BudgetExceededError(RuntimeError):
    pass


def _load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=0))
    tmp.replace(path)


class DeeplCache:
    """DE → RU sentence translations, cached by the German text."""

    def __init__(self, api_key: str, plan: str = "free", path: Path = CACHE_DIR / "deepl.json") -> None:
        self._key = api_key
        self._url = "https://api.deepl.com/v2/translate" if plan == "pro" else "https://api-free.deepl.com/v2/translate"
        self._path = path
        self._cache: dict[str, str] = _load(path)
        self.characters_sent = 0

    def missing(self, texts: list[str]) -> list[str]:
        return sorted({t for t in texts if t not in self._cache})

    def translate_all(self, texts: list[str]) -> dict[str, str]:
        todo = self.missing(texts)
        with httpx.Client(timeout=60) as client:
            for start in range(0, len(todo), 40):  # DeepL accepts up to 50 texts per request
                batch = todo[start : start + 40]
                response = client.post(
                    self._url,
                    headers={"Authorization": f"DeepL-Auth-Key {self._key}"},
                    json={"text": batch, "source_lang": "DE", "target_lang": "RU", "preserve_formatting": True},
                )
                response.raise_for_status()
                for text, result in zip(batch, response.json()["translations"], strict=True):
                    self._cache[text] = result["text"]
                self.characters_sent += sum(len(t) for t in batch)
                _save(self._path, self._cache)
        return {t: self._cache[t] for t in texts if t in self._cache}

    def get(self, text: str) -> str | None:
        return self._cache.get(text)


def _extract_json(text: str) -> dict:
    """
    The last complete JSON object in the reply. Models sometimes answer, then correct themselves
    ("... the topic must be one of the keys. Corrected: {...}"), so the last object wins.
    """
    decoder = json.JSONDecoder()
    found = None
    index = text.find("{")
    while index != -1:
        try:
            value, end = decoder.raw_decode(text, index)
        except ValueError:
            index = text.find("{", index + 1)
            continue
        if isinstance(value, dict):
            found = value
        index = text.find("{", end)
    if found is None:
        msg = "no JSON object in the reply"
        raise ValueError(msg)
    return found


class LlmClient:
    """One JSON answer per prompt, cached on disk by provider + model + prompt hash."""

    def __init__(self) -> None:
        self.provider = os.environ.get("GOETHE_LLM_PROVIDER", "openrouter").strip().lower()
        default_model = {"openrouter": "anthropic/claude-sonnet-5.5", "anthropic": "claude-sonnet-5-5"}
        self.model = os.environ.get("GOETHE_LLM_MODEL", default_model.get(self.provider, "")).strip()
        if not self.model:
            msg = "set GOETHE_LLM_MODEL"
            raise ValueError(msg)
        self.budget = float(os.environ.get("GOETHE_LLM_BUDGET_USD", "9.5"))
        self.spent = 0.0
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self._lock = threading.Lock()
        self._dir = CACHE_DIR / "llm" / re.sub(r"[^\w.-]+", "_", f"{self.provider}_{self.model}")
        if self.provider == "anthropic":
            import anthropic  # noqa: PLC0415 — only needed for this provider

            self._anthropic = anthropic.Anthropic()
        elif self.provider in ("openrouter", "openai"):
            base = (
                "https://openrouter.ai/api/v1" if self.provider == "openrouter" else os.environ["GOETHE_LLM_BASE_URL"]
            )
            key = os.environ.get("OPENROUTER_API_KEY" if self.provider == "openrouter" else "OPENAI_API_KEY", "")
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            self._http = httpx.Client(base_url=base.rstrip("/"), headers=headers, timeout=180)
        else:
            msg = f"unknown GOETHE_LLM_PROVIDER {self.provider!r}"
            raise ValueError(msg)

    def _cache_path(self, system: str, prompt: str) -> Path:
        key = hashlib.sha256(f"{system}\n\n{prompt}".encode()).hexdigest()
        return self._dir / key[:2] / f"{key}.json"

    def cached(self, system: str, prompt: str) -> dict | None:
        path = self._cache_path(system, prompt)
        return json.loads(path.read_text())["answer"] if path.exists() else None

    def ask(self, system: str, prompt: str, *, max_tokens: int = 1500) -> dict:
        hit = self.cached(system, prompt)
        if hit is not None:
            return hit
        with self._lock:
            if self.provider != "openai" and self.spent >= self.budget:
                msg = f"LLM budget of ${self.budget:.2f} reached"
                raise BudgetExceededError(msg)
        text, cost, usage_in, usage_out = self._call(system, prompt, max_tokens)
        answer = _extract_json(text)
        with self._lock:
            self.spent += cost
            self.calls += 1
            self.input_tokens += usage_in
            self.output_tokens += usage_out
        self._store(system, prompt, answer, cost)
        return answer

    def _store(self, system: str, prompt: str, answer: dict, cost: float) -> None:
        path = self._cache_path(system, prompt)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": self.model, "cost": cost, "answer": answer}, ensure_ascii=False))

    # --- OpenRouter Batch API (POST /batches): about half the price, results within minutes to 24 h ---

    def _batch_state_path(self) -> Path:
        return self._dir / "batches.json"

    def run_batch(self, items: list[tuple[str, str, int]], *, chunk: int = 800, poll_seconds: int = 60) -> None:
        """
        Ask all (system, prompt, max_tokens) items that are not cached yet as OpenRouter batches of up to
        `chunk` requests, one after another, putting the answers into the same cache `ask()` uses.

        OpenRouter refuses a batch whose worst-case cost (every answer at max_tokens) exceeds the balance,
        so callers size max_tokens to the item and the work is split into chunks. A batch submitted by an
        interrupted run is resumed (its id is kept in batches.json) instead of being paid for twice.
        """
        if self.provider != "openrouter":
            msg = "batches are implemented for OpenRouter only"
            raise ValueError(msg)
        calls_before = self.calls
        while self._run_one_batch(items, chunk, poll_seconds):
            if self.calls == calls_before:
                print("  stop: the last batch produced no usable answer; the rest go to direct calls")
                return
            calls_before = self.calls
            if self.spent >= self.budget:
                print(f"  stop: LLM budget of ${self.budget:.2f} reached")
                return

    def _store_result(self, result: dict) -> bool:
        """Cache one batch result under its custom_id (= the cache key of the prompt). False if unusable."""
        body = (result.get("response") or {}).get("body") or {}
        try:
            answer = _extract_json(body["choices"][0]["message"]["content"])
        except KeyError, IndexError, TypeError, ValueError, AttributeError:
            return False
        custom_id = result.get("custom_id") or ""
        path = self._dir / custom_id[:2] / f"{custom_id}.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"model": self.model, "cost": 0.0, "answer": answer}, ensure_ascii=False))
        return True

    def recover_batches(self) -> int:
        """Re-read every finished batch's results and cache answers an older parser rejected (no new cost)."""
        recovered = 0
        for done in _load(self._batch_state_path()).get("done", []):
            cursor = None
            while True:
                params = {"limit": 500, **({"cursor": cursor} if cursor else {})}
                page = self._http.get(f"/batches/{done['id']}/results", params=params).json()
                for result in page.get("data", []):
                    custom_id = result.get("custom_id") or ""
                    if not (self._dir / custom_id[:2] / f"{custom_id}.json").exists() and self._store_result(result):
                        recovered += 1
                if not page.get("has_more"):
                    break
                cursor = page.get("next_cursor")
        return recovered

    def _run_one_batch(self, items: list[tuple[str, str, int]], chunk: int, poll_seconds: int) -> bool:
        """Run (or resume) one batch; False when nothing is left to ask."""
        state_path = self._batch_state_path()
        state = _load(state_path)
        pending = state.get("pending")
        if pending is None:
            todo = {}
            for system, prompt, max_tokens in items:
                if self.cached(system, prompt) is None:
                    custom_id = self._cache_path(system, prompt).stem
                    if custom_id in state.get("failed_ids", []):
                        max_tokens *= 3  # it was cut off (or unparseable) last time
                    todo[custom_id] = (system, prompt, max_tokens)
                if len(todo) >= chunk:
                    break
            if not todo:
                return False
            body = {  # the docs require these top-level fields before "requests"
                "endpoint": "/v1/chat/completions",
                "model": self.model,
                "requests": [
                    {
                        "custom_id": custom_id,
                        "body": {
                            "max_tokens": max_tokens,
                            "temperature": 0,
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                        },
                    }
                    for custom_id, (system, prompt, max_tokens) in todo.items()
                ],
            }
            response = self._http.post("/batches", json=body)
            if response.status_code >= 400:
                msg = f"batch submit failed: {response.status_code} {response.text[:500]}"
                raise RuntimeError(msg)
            batch_id = response.json()["id"]
            # The prompts are kept so the answers can be cached under the same key as a sync call.
            pending = {"id": batch_id, "requests": {cid: [item[0], item[1]] for cid, item in todo.items()}}
            _save(state_path, {**state, "pending": pending})
            print(f"  submitted batch {batch_id} with {len(todo)} requests")
        batch_id = pending["id"]
        while True:
            batch = self._http.get(f"/batches/{batch_id}").json()
            status = batch.get("status")
            counts = batch.get("request_counts") or {}
            print(f"  batch {batch_id}: {status} {counts}", flush=True)
            if status in ("completed", "failed", "expired", "cancelled"):
                break
            threading.Event().wait(poll_seconds)
        failed = 0
        failed_ids: set[str] = set(state.get("failed_ids", []))
        cursor = None
        while True:
            params = {"limit": 500, **({"cursor": cursor} if cursor else {})}
            page = self._http.get(f"/batches/{batch_id}/results", params=params).json()
            for result in page.get("data", []):
                if self._store_result(result):
                    self.calls += 1
                else:
                    failed += 1
                    failed_ids.add(result.get("custom_id"))
            if not page.get("has_more"):
                break
            cursor = page.get("next_cursor")
        usage = batch.get("usage") or {}
        self.spent += float(usage.get("cost") or 0.0)
        self.input_tokens += int(usage.get("prompt_tokens") or 0)
        self.output_tokens += int(usage.get("completion_tokens") or 0)
        done = state.get("done", []) + [
            {"id": batch_id, "status": batch.get("status"), "usage": usage, "failed": failed}
        ]
        _save(state_path, {"done": done, "failed_ids": sorted(failed_ids)})
        print(
            f"  batch {batch_id} finished: {batch.get('status')}, {failed} unusable answers, cost {usage.get('cost')}"
        )
        return True

    def _call(self, system: str, prompt: str, max_tokens: int) -> tuple[str, float, int, int]:
        if self.provider == "anthropic":
            message = self._anthropic.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(block.text for block in message.content if block.type == "text")
            # Cost is not reported by the API; the budget guard uses list prices per million tokens.
            price_in = float(os.environ.get("GOETHE_LLM_PRICE_IN", "2"))
            price_out = float(os.environ.get("GOETHE_LLM_PRICE_OUT", "10"))
            usage = message.usage
            cost = (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1e6
            return text, cost, usage.input_tokens, usage.output_tokens
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if self.provider == "openrouter":
            body["usage"] = {"include": True}  # OpenRouter then reports the exact cost of the call
        for attempt in range(4):
            response = self._http.post("/chat/completions", json=body)
            if response.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                threading.Event().wait(5 * (attempt + 1))
                continue
            response.raise_for_status()
            break
        data = response.json()
        usage = data.get("usage") or {}
        return (
            data["choices"][0]["message"]["content"],
            float(usage.get("cost") or 0.0),
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
        )
