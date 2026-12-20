"""Agente Quant: punteggio spiegato per un candidato (Blocco 61).

Ogni numero usato e' ricalcolabile. Dati mancanti abbassano la confidenza
invece di essere riempiti con valori finti.
"""
from __future__ import annotations

from typing import Any


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:  # nan
        return None
    return v


def score_candidate(data: dict[str, Any]) -> dict[str, Any]:
    """Return score 0-100, direction, reason, numbers used, confidence class."""
    rsi = _num(data.get("rsi"))
    macd = _num(data.get("macd"))
    atr = _num(data.get("atr"))
    delta = _num(data.get("delta"))
    volume = _num(data.get("volume"))
    avg_volume = _num(data.get("avg_volume"))
    stop = _num(data.get("stop"))
    target = _num(data.get("target"))
    price = _num(data.get("price"))

    used: list[str] = []
    score = 50.0  # neutral base

    if rsi is not None:
        used.append(f"RSI={rsi:.2f}")
        if rsi > 55:
            score += 15
        elif rsi < 45:
            score -= 15
    if macd is not None:
        used.append(f"MACD={macd:.4f}")
        if macd > 0:
            score += 15
        elif macd < 0:
            score -= 15
    if delta is not None:
        used.append(f"delta={delta:.2f}")
        if delta > 0:
            score += 10
        elif delta < 0:
            score -= 10
    if volume is not None and avg_volume is not None and avg_volume > 0:
        used.append(f"volume={volume:.0f} (media {avg_volume:.0f})")
        if volume > avg_volume * 1.2:
            score += 10
        elif volume < avg_volume * 0.8:
            score -= 5
    if atr is not None:
        used.append(f"ATR={atr:.4f}")
    if stop is not None:
        used.append(f"stop={stop:.4f}")
    if target is not None:
        used.append(f"target={target:.4f}")
    if price is not None:
        used.append(f"prezzo={price:.4f}")

    score = max(0.0, min(100.0, score))

    if score >= 60:
        direction = "long"
    elif score <= 40:
        direction = "short"
    else:
        direction = "hold"

    # confidence class by missing data count
    fields = [rsi, macd, atr, delta, volume, stop, target, price]
    missing = sum(1 for f in fields if f is None)
    if missing == 0:
        confidence = "alta"
    elif missing <= 2:
        confidence = "media"
    else:
        confidence = "bassa"

    # reason in 2-3 simple lines
    lines = []
    if direction == "long":
        lines.append("Il punteggio e' alto: i segnali puntano verso l'alto.")
    elif direction == "short":
        lines.append("Il punteggio e' basso: i segnali puntano verso il basso.")
    else:
        lines.append("Il punteggio e' neutro: nessuna direzione chiara.")
    if missing > 0:
        lines.append(f"Mancano {missing} dato/i: confidenza abbassata.")
    else:
        lines.append("Tutti i dati richiesti sono presenti.")
    reason = " ".join(lines)

    return {
        "score": round(score, 2),
        "direction": direction,
        "reason": reason,
        "numbers": used,
        "confidence": confidence,
        "missing_count": missing,
    }
