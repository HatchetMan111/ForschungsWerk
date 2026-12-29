"""OpenRouter-Key-Prüfung und Modellkatalog."""
from __future__ import annotations

import re
import time
from typing import Any

import httpx

from . import config

_model_cache: dict[str, Any] = {"ts": 0.0, "models": []}
_CACHE_TTL = 600.0

# Reihenfolge der Empfehlungen für die Modellauswahl (Regex auf die Modell-ID).
_RECOMMENDED_PATTERNS: list[tuple[str, str]] = [
    (r"^anthropic/claude-opus-5(\.\d+)?$", "Claude Opus 5 – stärkste Wahl für source-heavy Research"),
    (r"^anthropic/claude-sonnet-5(\.\d+)?$", "Claude Sonnet 5 – guter Allrounder"),
    (r"^openai/gpt-6(\.\d+)?-astra$", "GPT-6 Astra – starke Synthese"),
    (r"^openai/gpt-6(\.\d+)?$", "GPT-6 – OpenAI-Flaggschiff"),
    (r"^google/gemini-4-neon$", "Gemini 4 Neon – großes Kontextfenster"),
    (r"^deepseek/deepseek-v4\.\d+-flash(-\d+)?$", "DeepSeek V4 Flash – günstig & stark"),
    (r"^deepseek/deepseek-v4\.\d+$", "DeepSeek V4 – günstig & stark"),
    (r"^moonshotai/kimi-k3(\.\d+)?$", "Kimi K3 – starkes Open-Weight-Modell"),
    (r"^minimax/minimax-m4$", "MiniMax M4 – gute Alternative"),
    (r"^z-ai/glm-5\.\d+$", "GLM-5 – starkes Open-Weight-Modell"),
    (r"^qwen/qwen4-max$", "Qwen 4 Max – starkes Open-Weight-Modell"),
    (r"^x-ai/grok-4\.\d+$", "Grok 4 – xAI"),
]


class OpenRouterError(Exception):
    pass


def _pricing_per_million(value: Any) -> float | None:
    try:
        return float(value) * 1_000_000
    except (TypeError, ValueError):
        return None


def _is_chat_model(entry: dict[str, Any]) -> bool:
    arch = entry.get("architecture") or {}
    out_mods = arch.get("output_modalities")
    if isinstance(out_mods, list) and out_mods and "text" not in out_mods:
        return False
    in_mods = arch.get("input_modalities")
    if isinstance(in_mods, list) and in_mods and "text" not in in_mods:
        return False
    mid = str(entry.get("id") or "")
    if not mid:
        return False
    # Service-Varianten, die keine normalen Chat-Modelle sind
    if mid.endswith(":batch") or mid.endswith(":tee"):
        return False
    return True


def _recommendation_rank(model_id: str) -> tuple[int, str] | None:
    for idx, (pattern, reason) in enumerate(_RECOMMENDED_PATTERNS):
        if re.search(pattern, model_id):
            return idx, reason
    return None


def normalize_models(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not _is_chat_model(entry):
            continue
        mid = str(entry.get("id"))
        pricing = entry.get("pricing") or {}
        prompt = _pricing_per_million(pricing.get("prompt"))
        completion = _pricing_per_million(pricing.get("completion"))
        rank = _recommendation_rank(mid)
        models.append(
            {
                "id": mid,
                "name": str(entry.get("name") or mid),
                "context_length": entry.get("context_length"),
                "pricing": {
                    "prompt_per_m": prompt,
                    "completion_per_m": completion,
                },
                "supported_parameters": entry.get("supported_parameters") or [],
                "recommended": rank is not None,
                "recommendation": rank[1] if rank else "",
                "recommendation_rank": rank[0] if rank else 999,
                "free": prompt == 0 and completion == 0,
            }
        )
    models.sort(key=lambda m: (m["recommendation_rank"], m["name"].lower()))
    return models


def pick_default_model(models: list[dict[str, Any]]) -> str:
    for model in models:
        if model.get("recommended"):
            return str(model["id"])
    return str(models[0]["id"]) if models else ""


def refresh_model_cache(models: list[dict[str, Any]]) -> None:
    _model_cache["ts"] = time.monotonic()
    _model_cache["models"] = models


async def fetch_models(api_key: str | None = None, force: bool = False) -> list[dict[str, Any]]:
    if not force and _model_cache["models"] and time.monotonic() - _model_cache["ts"] < _CACHE_TTL:
        return _model_cache["models"]
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(f"{config.openrouter_base_url()}/models", headers=headers)
    except Exception as exc:
        if _model_cache["models"]:
            return _model_cache["models"]
        raise OpenRouterError(f"OpenRouter-Modellliste nicht erreichbar: {exc}") from exc
    if resp.status_code != 200:
        if _model_cache["models"]:
            return _model_cache["models"]
        raise OpenRouterError(_extract_error(resp))
    try:
        data = resp.json().get("data") or []
    except Exception as exc:
        raise OpenRouterError("Ungültige Antwort der OpenRouter-Modellliste.") from exc
    models = normalize_models(data)
    refresh_model_cache(models)
    return models


async def validate_key(api_key: str) -> dict[str, Any]:
    """Prüft einen OpenRouter-Key über /key und liefert Kontoinfos zurück."""
    api_key = (api_key or "").strip()
    if not api_key:
        raise OpenRouterError("Kein API-Key angegeben.")
    if config.skip_openrouter_check():
        return {"valid": True, "label": "Testmodus", "usage": None, "limit": None, "limit_remaining": None}
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{config.openrouter_base_url()}/key", headers=headers)
    except Exception as exc:
        raise OpenRouterError(f"OpenRouter nicht erreichbar: {exc}") from exc
    if resp.status_code in (401, 403):
        raise OpenRouterError("OpenRouter-Key wurde abgelehnt (ungültig oder deaktiviert).")
    if resp.status_code != 200:
        raise OpenRouterError(_extract_error(resp))
    try:
        data = resp.json().get("data") or {}
    except Exception as exc:
        raise OpenRouterError("Ungültige Antwort von OpenRouter /key.") from exc
    return {
        "valid": True,
        "label": data.get("label") or "",
        "usage": data.get("usage"),
        "limit": data.get("limit"),
        "limit_remaining": data.get("limit_remaining"),
        "is_free_tier": data.get("is_free_tier"),
    }


def _extract_error(resp: httpx.Response) -> str:
    detail = ""
    try:
        body = resp.json()
        err = body.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or "")
        elif err:
            detail = str(err)
    except Exception:
        detail = (resp.text or "")[:200]
    if resp.status_code == 429:
        return "OpenRouter meldet Rate-Limit (429). Bitte später erneut versuchen."
    return f"OpenRouter-Fehler (HTTP {resp.status_code}){': ' + detail if detail else ''}"
