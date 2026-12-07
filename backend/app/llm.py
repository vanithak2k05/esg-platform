"""LLM gateway with full tracking (tokens, latency, cost, retries, errors).

If ANTHROPIC_API_KEY is unset, `available()` is False and callers must use their
deterministic path. Nothing is mocked: no key => no call => no tracked usage.
"""
import time
import httpx
from . import config, db


def available() -> bool:
    return bool(config.ANTHROPIC_API_KEY)


def complete(prompt: str, *, system: str = "", workflow_id=None, agent="", purpose="",
             max_tokens=600, retries=2) -> str | None:
    if not available():
        return None
    last_err = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": config.LLM_MODEL, "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=60,
            )
            r.raise_for_status()
            data = r.json()
            ti = data.get("usage", {}).get("input_tokens", 0)
            to = data.get("usage", {}).get("output_tokens", 0)
            cost = ti / 1e6 * config.LLM_PRICE_IN_PER_MTOK + to / 1e6 * config.LLM_PRICE_OUT_PER_MTOK
            _log(workflow_id, agent, purpose, ti, to, (time.perf_counter() - t0) * 1000, cost, "ok", None)
            return "".join(b.get("text", "") for b in data.get("content", []))
        except Exception as e:  # noqa: BLE001 - tracked then retried
            last_err = str(e)
            _log(workflow_id, agent, purpose, 0, 0, (time.perf_counter() - t0) * 1000, 0,
                 "retry" if attempt < retries else "failed", last_err)
            time.sleep(0.5 * (attempt + 1))
    return None


def _log(workflow_id, agent, purpose, ti, to, ms, cost, status, err):
    db.insert("llm_calls", {"id": db.new_id("llm"), "workflow_id": workflow_id, "agent": agent,
                            "model": config.LLM_MODEL, "purpose": purpose, "tokens_in": ti,
                            "tokens_out": to, "latency_ms": ms, "cost_usd": cost,
                            "status": status, "error": err, "at": db.now()})
