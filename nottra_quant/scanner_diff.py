"""Block 54: difference between the latest scanner run and the previous one.

The comparison uses real saved reports only. If the previous full scan is not
in the repo (``reports/block51_previous.json`` or the runtime ``previous.json``)
the answer says so clearly with ``available=False`` and a plain reason; it
never invents a previous run.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CURRENT_PATH = ROOT / "reports" / "block51.json"
PREVIOUS_PATH = ROOT / "reports" / "block51_previous.json"
RUNTIME_PREVIOUS_PATH = ROOT / "paper" / "scanner51" / "previous.json"
NO_PREVIOUS_REASON = (
    "nessun giro precedente completo nel repo (reports/block51_previous.json assente): "
    "la variazione sarà disponibile dal prossimo giro salvato"
)


def _rows_by_asset(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in report.get("rows") or []:
        if isinstance(row, dict) and row.get("asset"):
            out[str(row["asset"])] = row
    return out


def _score(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "asset": row.get("asset") or "non misurato",
        "name": row.get("name") or "non misurato",
        "signal": row.get("signal") or "non misurato",
        "rule": row.get("rule") or "non misurato",
        "entry_status": row.get("entry_status") or "non misurato",
        "score": _score(row.get("score")),
    }


def build_diff(
    current: dict[str, Any] | None,
    previous: dict[str, Any] | None,
    *,
    current_source: str = "reports/block51.json",
    previous_source: str = "reports/block51_previous.json",
) -> dict[str, Any]:
    """Compare two scanner reports by market. Real rows only, no estimates."""
    if not isinstance(current, dict) or not current.get("rows"):
        return {
            "available": False,
            "reason": "giro corrente assente o senza mercati",
            "current_generated_at": "non misurato",
            "previous_generated_at": "non misurato",
            "source_current": current_source,
            "source_previous": previous_source,
            "counts": {},
            "added": [],
            "removed": [],
            "score_changes": [],
            "signal_changes": [],
            "entry_changes": [],
        }
    current_ts = current.get("generated_at") or "non misurato"
    base: dict[str, Any] = {
        "available": False,
        "reason": "",
        "current_generated_at": current_ts,
        "previous_generated_at": "non misurato",
        "source_current": current_source,
        "source_previous": previous_source,
        "counts": {},
        "added": [],
        "removed": [],
        "score_changes": [],
        "signal_changes": [],
        "entry_changes": [],
    }
    if not isinstance(previous, dict) or not previous.get("rows"):
        base["reason"] = NO_PREVIOUS_REASON
        return base
    previous_ts = previous.get("generated_at") or "non misurato"
    base["previous_generated_at"] = previous_ts
    if previous_ts == current_ts and previous.get("rows") == current.get("rows"):
        base["reason"] = "nessun giro precedente distinto: stesso generated_at e stessi mercati"
        return base
    cur_map = _rows_by_asset(current)
    prev_map = _rows_by_asset(previous)
    added = [_brief(cur_map[a]) for a in cur_map if a not in prev_map]
    removed = [_brief(prev_map[a]) for a in prev_map if a not in cur_map]
    score_changes: list[dict[str, Any]] = []
    signal_changes: list[dict[str, Any]] = []
    entry_changes: list[dict[str, Any]] = []
    unchanged = 0
    for asset in cur_map:
        if asset not in prev_map:
            continue
        cur_row, prev_row = cur_map[asset], prev_map[asset]
        changed = False
        cur_score, prev_score = _score(cur_row.get("score")), _score(prev_row.get("score"))
        if cur_score is not None and prev_score is not None and round(cur_score, 4) != round(prev_score, 4):
            score_changes.append({
                "asset": asset,
                "previous": round(prev_score, 2),
                "current": round(cur_score, 2),
                "delta": round(cur_score - prev_score, 2),
            })
            changed = True
        cur_sig, prev_sig = str(cur_row.get("signal") or "non misurato"), str(prev_row.get("signal") or "non misurato")
        cur_rule, prev_rule = str(cur_row.get("rule") or ""), str(prev_row.get("rule") or "")
        if cur_sig != prev_sig or cur_rule != prev_rule:
            signal_changes.append({
                "asset": asset,
                "previous": prev_sig + (" · " + prev_rule if prev_rule else ""),
                "current": cur_sig + (" · " + cur_rule if cur_rule else ""),
            })
            changed = True
        cur_entry, prev_entry = str(cur_row.get("entry_status") or "non misurato"), str(prev_row.get("entry_status") or "non misurato")
        if cur_entry != prev_entry:
            entry_changes.append({"asset": asset, "previous": prev_entry, "current": cur_entry})
            changed = True
        if not changed:
            unchanged += 1
    score_changes.sort(key=lambda item: (abs(item["delta"]), item["asset"]), reverse=True)
    base.update({
        "available": True,
        "reason": "",
        "counts": {
            "current_markets": len(cur_map),
            "previous_markets": len(prev_map),
            "added": len(added),
            "removed": len(removed),
            "score_changed": len(score_changes),
            "score_up": sum(1 for item in score_changes if item["delta"] > 0),
            "score_down": sum(1 for item in score_changes if item["delta"] < 0),
            "signal_changed": len(signal_changes),
            "entry_changed": len(entry_changes),
            "unchanged": unchanged,
        },
        "added": added,
        "removed": removed,
        "score_changes": score_changes,
        "signal_changes": signal_changes,
        "entry_changes": entry_changes,
    })
    return base


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_scanner_diff(
    current_path: str | Path | None = None,
    previous_path: str | Path | None = None,
    runtime_previous_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load current and previous saved scans from disk and compare them."""
    cur_file = Path(current_path) if current_path is not None else ROOT / "reports" / "block51.json"
    prev_file = Path(previous_path) if previous_path is not None else ROOT / "reports" / "block51_previous.json"
    rt_file = Path(runtime_previous_path) if runtime_previous_path is not None else ROOT / "paper" / "scanner51" / "previous.json"
    current = _read_json(cur_file)
    previous = _read_json(prev_file)
    used_prev = prev_file
    if previous is None:
        previous = _read_json(rt_file)
        used_prev = rt_file
    try:
        cur_label = str(cur_file.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        cur_label = str(cur_file).replace("\\", "/")
    try:
        prev_label = str(used_prev.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        prev_label = str(used_prev).replace("\\", "/")
    if previous is None:
        prev_label = "reports/block51_previous.json"
    return build_diff(current, previous, current_source=cur_label, previous_source=prev_label)
