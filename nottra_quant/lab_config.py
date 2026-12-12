"""Read the strategy lab configuration.

``configs/strategies.json`` declares every parameter, grid and timeframe.
The code never hard-codes a strategy number: this module is the single
reader, and a missing file or a missing strategy raises instead of falling
back to a hidden default.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "configs" / "strategies.json"


def lab_config_path() -> Path:
    override = os.environ.get("NOTTRA_STRATEGIES_CONFIG", "")
    return Path(override) if override else DEFAULT_PATH


def load_lab_config(path: Path | None = None) -> dict[str, Any]:
    target = path if path is not None else lab_config_path()
    if not target.exists():
        raise FileNotFoundError(f"strategies config not found: {target}")
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or "strategies" not in payload:
        raise ValueError(f"bad strategies config: {target}")
    return payload


def lab_entry(name: str, path: Path | None = None) -> dict[str, Any]:
    config = load_lab_config(path)
    strategies = config.get("strategies") or {}
    if name not in strategies:
        raise KeyError(f"strategy {name!r} not declared in the lab config")
    return dict(strategies[name])


def lab_defaults(name: str, path: Path | None = None) -> dict[str, Any]:
    return dict(lab_entry(name, path).get("defaults") or {})


def lab_grid(name: str, path: Path | None = None) -> list[dict[str, Any]]:
    grid = lab_entry(name, path).get("grid") or []
    defaults = lab_defaults(name, path)
    rows: list[dict[str, Any]] = []
    for item in grid:
        merged = dict(defaults)
        merged.update(item or {})
        rows.append(merged)
    return rows or [defaults]


def lab_timeframe(name: str, path: Path | None = None) -> str:
    return str(lab_entry(name, path).get("timeframe") or "1h")


def lab_names(path: Path | None = None) -> list[str]:
    config = load_lab_config(path)
    return list((config.get("strategies") or {}).keys())


def lab_costs(path: Path | None = None) -> dict[str, float]:
    config = load_lab_config(path)
    costs = config.get("costs") or {}
    return {
        "commission": float(costs.get("commission_per_side", 0.001)),
        "slippage": float(costs.get("slippage_per_side", 0.0005)),
    }


REGIME_LABELS = ("trend_up", "trend_down", "range", "fragile")


def lab_regimes(name: str, path: Path | None = None) -> tuple[str, ...] | None:
    """Regimes the strategy declares it is designed for, or None if undeclared.

    An undeclared strategy is never silently filtered: measurement code
    treats None as "no declaration", the lab filter treats it as "allowed
    everywhere" only when the global switch is on and the strategy has no
    declaration (which the config in this repo does not do).
    """
    entry = lab_entry(name, path)
    declared = entry.get("regimes")
    if declared is None:
        return None
    labels = tuple(str(item) for item in declared)
    unknown = [label for label in labels if label not in REGIME_LABELS]
    if unknown:
        raise ValueError(f"strategy {name!r} declares unknown regimes: {unknown}")
    return labels


def lab_regime_filter_enabled(path: Path | None = None) -> bool:
    config = load_lab_config(path)
    return bool(config.get("regime_filter_enabled", False))


def lab_regime_filter_strategies(path: Path | None = None) -> list[str] | None:
    """Strategies the regime filter is ON for, or None for the global switch.

    ``regime_filter_strategies`` in the config, when present, is the only
    list that gets the filter (Block 7 per-strategy switch). When absent,
    the old global ``regime_filter_enabled`` applies to every strategy
    that declares regimes.
    """
    config = load_lab_config(path)
    declared = config.get("regime_filter_strategies")
    if declared is None:
        return None
    return [str(item) for item in declared]


def lab_regime_filter_active(strategy: str, path: Path | None = None) -> bool:
    selected = lab_regime_filter_strategies(path)
    if selected is not None:
        return strategy in selected
    return lab_regime_filter_enabled(path)


def lab_regime_limits(name: str, path: Path | None = None) -> dict[str, Any]:
    """Per-strategy regime-limit overrides from the strategy entry, if any."""
    entry = lab_entry(name, path)
    overrides = entry.get("regime_limits") or {}
    return dict(overrides)


def lab_sentiment_stake_enabled(path: Path | None = None) -> bool:
    config = load_lab_config(path)
    return bool(config.get("sentiment_stake_enabled", False))
