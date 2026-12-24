"""Blocco 68: AI online gratuita (Gemini, piano gratuito senza carta) per le spiegazioni.

Legge i titoli RSS che il progetto gia' prende (``agent_news``) e chiede
all'AI online una spiegazione in italiano della proposta, con fonte e data.

Regole di sicurezza:

- la chiave sta **solo** in un file locale git-ignored ``configs/ai.local.json``
  (oppure nella variabile d'ambiente ``GEMINI_API_KEY``); non viene mai scritta
  nei log, nei report, nelle risposte o nel repository;
- se la chiave manca, internet non c'e' o il servizio risponde male, tutto
  continua a funzionare con le regole e la spiegazione diventa
  ``Spiegazione non disponibile: <motivo>``; nessuna eccezione, nessun dato inventato;
- piano gratuito senza carta di credito: si usa l'API pubblica di Google
  Gemini con la chiave creata nel piano free (nessuna carta richiesta);
- il prompt vieta previsioni e promesse di rendimento.

Uso da codice: ``explain_proposal(proposal, news_items)``.
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOCAL_CONFIG = ROOT / "configs" / "ai.local.json"
ENV_KEY = "GEMINI_API_KEY"
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODEL = "gemini-2.0-flash"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
UNAVAILABLE_PREFIX = "Spiegazione non disponibile"
MAX_NEWS = 6
TIMEOUT_S = 12.0


def _load_local(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def load_settings(path: str | Path | None = None) -> dict[str, Any]:
    """Provider, model and key from the local git-ignored file or environment.

    The returned dict contains the key in memory only: callers must never print it.
    """
    target = Path(path) if path is not None else LOCAL_CONFIG
    raw = _load_local(target)
    key = str(raw.get("api_key") or "").strip() or os.environ.get(ENV_KEY, "").strip()
    model = str(raw.get("model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    provider = str(raw.get("provider") or DEFAULT_PROVIDER).strip().lower() or DEFAULT_PROVIDER
    return {"provider": provider, "model": model, "api_key": key, "config_path": str(target)}


def status(path: str | Path | None = None) -> dict[str, Any]:
    """Key presence only (never the key itself)."""
    settings = load_settings(path)
    return {
        "provider": settings["provider"],
        "model": settings["model"],
        "key_present": bool(settings["api_key"]),
        "local_config": "configs/ai.local.json",
        "key_env": ENV_KEY,
        "free_plan": "piano gratuito senza carta di credito (Google AI Studio / Gemini API)",
        "note": "La chiave non compare mai in log, report o risposte.",
    }


def _news_sources(news_items: list[dict[str, Any]]) -> list[dict[str, str]]:
    out = []
    for item in (news_items or [])[:MAX_NEWS]:
        out.append({
            "title": str(item.get("title") or "")[:200],
            "source": str(item.get("source") or ""),
            "date": str(item.get("date") or item.get("published_at") or "")[:19],
            "link": str(item.get("link") or ""),
        })
    return out


def _prompt(proposal: dict[str, Any], sources: list[dict[str, str]]) -> str:
    lines = [
        "Sei un assistente che spiega, in italiano semplice, una proposta di trading in paper.",
        "Regole: massimo 130 parole; usa solo i numeri e i titoli forniti; non inventare;",
        "non fare previsioni; non promettere rendimenti; non dare consigli di investimento;",
        "cita la fonte e la data per ogni titolo di notizia usato; se non ci sono notizie utili, scrivilo.",
        "",
        "Proposta:",
        json.dumps(proposal, ensure_ascii=False, default=str)[:1500],
        "",
        "Titoli RSS (fonte, data):",
    ]
    if sources:
        for s in sources:
            lines.append(f"- {s['title']} ({s['source']}, {s['date']})")
    else:
        lines.append("- nessuna notizia disponibile")
    return "\n".join(lines)


def _post_gemini(url: str, key: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    import requests

    response = requests.post(
        url,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json=payload,
        timeout=timeout,
    )
    if getattr(response, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {int(response.status_code)}")
    return response.json()


def _extract_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    candidates = payload.get("candidates") or []
    if not candidates:
        return ""
    parts = (((candidates[0] or {}).get("content") or {}).get("parts") or [])
    text = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
    return " ".join(text.split())[:1200]


def explain_proposal(
    proposal: dict[str, Any],
    news_items: list[dict[str, Any]] | None = None,
    *,
    config_path: str | Path | None = None,
    post_fn: Any = None,
    timeout: float = TIMEOUT_S,
) -> dict[str, Any]:
    """Italian explanation of a paper proposal. Never raises; never returns the key."""
    sources = _news_sources(news_items or [])
    settings = load_settings(config_path)
    base: dict[str, Any] = {
        "provider": settings["provider"],
        "model": settings["model"],
        "sources": sources,
        "news_count": len(sources),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    if not settings["api_key"]:
        return {**base, "available": False, "reason": "chiave assente",
                "text": f"{UNAVAILABLE_PREFIX}: AI online non configurata (manca la chiave locale, file configs/ai.local.json non versionato). Le regole funzionano lo stesso."}
    if settings["provider"] != "gemini":
        return {**base, "available": False, "reason": "provider non supportato",
                "text": f"{UNAVAILABLE_PREFIX}: provider AI online non supportato. Le regole funzionano lo stesso."}
    url = GEMINI_URL.format(model=settings["model"])
    payload = {
        "contents": [{"role": "user", "parts": [{"text": _prompt(proposal, sources)}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 260},
    }
    try:
        poster = post_fn or _post_gemini
        raw = poster(url, settings["api_key"], payload, timeout)
        text = _extract_text(raw)
    except Exception as exc:  # noqa: BLE001 - declared, never invented; key never included
        return {**base, "available": False, "reason": f"errore o rete assente ({type(exc).__name__})",
                "text": f"{UNAVAILABLE_PREFIX}: AI online non raggiungibile o errore ({type(exc).__name__}). Le regole funzionano lo stesso."}
    if not text:
        return {**base, "available": False, "reason": "risposta vuota",
                "text": f"{UNAVAILABLE_PREFIX}: l'AI online non ha restituito testo. Le regole funzionano lo stesso."}
    cited = [f"{s['source']} {s['date']}".strip() for s in sources if s["source"] or s["date"]]
    return {**base, "available": True, "reason": None, "text": text, "citations": cited}
