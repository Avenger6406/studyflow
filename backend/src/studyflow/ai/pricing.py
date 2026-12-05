"""Token prices used for cost estimates (USD per 1M tokens).

Standard Gemini Flash list prices as of December 2026 (introductory prices are
half of these until 31 Dec 2026; the free tier costs nothing). Override with
``STUDYFLOW_PRICES_JSON`` when prices change. Local models cost nothing per call.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Price:
    input_per_m: float
    output_per_m: float


DEFAULT_PRICES: dict[str, Price] = {
    "gemini-flash-latest": Price(1.50, 7.50),
    "gemini-3.8-flash": Price(1.50, 7.50),
    "gemini-3.7-flash": Price(1.50, 7.50),
    "gemini-3.6-flash": Price(1.50, 7.50),
    "gemini-flash-lite-latest": Price(0.25, 1.50),
}


def _overrides() -> dict[str, Price]:
    raw = os.environ.get("STUDYFLOW_PRICES_JSON")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return {k: Price(float(v[0]), float(v[1])) for k, v in data.items()}
    except (ValueError, TypeError, KeyError, IndexError):
        return {}


def estimate_cost(model: str, input_tokens: int, output_tokens: int, provider: str) -> float:
    if provider in {"replay", "rules", "openai-local"}:
        return 0.0
    prices = {**DEFAULT_PRICES, **_overrides()}
    price = prices.get(model)
    if price is None:
        family = "gemini-flash-lite-latest" if "lite" in model else "gemini-flash-latest"
        price = prices[family] if model.startswith("gemini") else Price(1.50, 7.50)
    return round(input_tokens / 1e6 * price.input_per_m + output_tokens / 1e6 * price.output_per_m, 6)
