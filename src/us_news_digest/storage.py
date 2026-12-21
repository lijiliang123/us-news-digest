"""无数据库文件存储层：维护 data/daily/YYYY-MM-DD.json、index.json 与 seen.json。"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from typing import Any

from .models import DailyDigest


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)


def daily_file_path(data_dir: Path, date_str: str) -> Path:
    return data_dir / "daily" / f"{date_str}.json"


def load_seen(data_dir: Path) -> dict[str, str]:
    raw = _read_json(data_dir / "seen.json", {})
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items()}


def load_index(data_dir: Path) -> list[dict[str, Any]]:
    raw = _read_json(data_dir / "index.json", {"dates": []})
    if isinstance(raw, dict) and isinstance(raw.get("dates"), list):
        return raw["dates"]
    return []


def load_daily_digest(data_dir: Path, date_str: str) -> DailyDigest | None:
    path = daily_file_path(data_dir, date_str)
    if not path.is_file():
        return None
    raw = _read_json(path, None)
    if not isinstance(raw, dict):
        return None
    return DailyDigest.from_dict(raw)


def list_daily_digests(data_dir: Path) -> list[DailyDigest]:
    daily_dir = data_dir / "daily"
    if not daily_dir.is_dir():
        return []
    digests: list[DailyDigest] = []
    for path in sorted(daily_dir.glob("*.json"), reverse=True):
        raw = _read_json(path, None)
        if isinstance(raw, dict) and raw.get("date"):
            digests.append(DailyDigest.from_dict(raw))
    digests.sort(key=lambda d: d.date, reverse=True)
    return digests


def _prune_seen(seen: dict[str, str], current_date: str, retention_days: int) -> dict[str, str]:
    try:
        ref = datetime.strptime(current_date, "%Y-%m-%d").date()
    except ValueError:
        return seen
    min_date = ref - timedelta(days=max(1, retention_days))
    kept: dict[str, str] = {}
    for fp, date_str in seen.items():
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if d >= min_date:
            kept[fp] = date_str
    return kept


def save_daily_digest(
    digest: DailyDigest,
    data_dir: Path,
    seen_retention_days: int = 7,
) -> Path:
    """幂等保存当日 JSON，并重建 index.json 与更新 seen.json。"""
    target = daily_file_path(data_dir, digest.date)
    _write_json(target, digest.to_dict())

    # 更新 seen.json
    seen = load_seen(data_dir)
    for items in digest.categories.values():
        for item in items:
            if item.id:
                seen[item.id] = digest.date
    seen = _prune_seen(seen, digest.date, seen_retention_days)
    _write_json(data_dir / "seen.json", seen)

    # 重建 index.json（以 daily/ 目录下所有日期文件为准，确保永远一致）
    all_digests = list_daily_digests(data_dir)
    index_entries = []
    for d in all_digests:
        counts = {cat: len(items) for cat, items in d.categories.items()}
        index_entries.append(
            {
                "date": d.date,
                "generated_at": d.generated_at,
                "total": d.total_items,
                "counts": counts,
            }
        )
    _write_json(
        data_dir / "index.json",
        {
            "updated_at": digest.generated_at,
            "dates": index_entries,
        },
    )
    return target
