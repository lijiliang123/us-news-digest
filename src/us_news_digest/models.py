"""核心数据模型定义。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Any

CST = timezone(timedelta(hours=8))


def format_cst(iso_str: str) -> str:
    """将 ISO-8601 时间格式化为北京时间 MM-DD HH:MM。"""
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(CST).strftime("%m-%d %H:%M")
    except ValueError:
        return iso_str[:16]


@dataclass
class SourceConfig:
    id: str
    name: str
    category: str
    url: str
    enabled: bool = True
    priority: int = 1
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class CategoryConfig:
    key: str
    name: str
    description: str
    max_items: int = 6
    candidate_limit: int = 25


@dataclass
class RawItem:
    id: str
    source_id: str
    source_name: str
    category: str
    title: str
    url: str
    summary_raw: str = ""
    published_at: str = ""
    author: str = ""
    tags_raw: list[str] = field(default_factory=list)
    priority: int = 1


@dataclass
class SourceStatus:
    source_id: str
    source_name: str
    category: str
    ok: bool
    fetched_count: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceStatus:
        return cls(
            source_id=str(data.get("source_id", "")),
            source_name=str(data.get("source_name", "")),
            category=str(data.get("category", "")),
            ok=bool(data.get("ok", False)),
            fetched_count=int(data.get("fetched_count", 0)),
            error=str(data.get("error", "")),
        )


@dataclass
class DigestItem:
    id: str
    category: str
    title_zh: str
    summary_zh: str
    title_en: str
    url: str
    source_id: str
    source_name: str
    published_at: str
    summary_en: str = ""
    published_cst: str = ""
    importance: str = "featured"
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.published_cst and self.published_at:
            self.published_cst = format_cst(self.published_at)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DigestItem:
        return cls(
            id=str(data.get("id", "")),
            category=str(data.get("category", "")),
            title_zh=str(data.get("title_zh", "")),
            summary_zh=str(data.get("summary_zh", "")),
            title_en=str(data.get("title_en", "")),
            summary_en=str(data.get("summary_en", "")),
            url=str(data.get("url", "")),
            source_id=str(data.get("source_id", "")),
            source_name=str(data.get("source_name", "")),
            published_at=str(data.get("published_at", "")),
            published_cst=str(data.get("published_cst", "")),
            importance=str(data.get("importance", "featured")),
            tags=[str(t) for t in data.get("tags", []) if str(t).strip()],
        )


@dataclass
class DailyDigest:
    date: str
    generated_at: str
    llm_provider: str
    llm_model: str
    source_status: list[SourceStatus] = field(default_factory=list)
    categories: dict[str, list[DigestItem]] = field(default_factory=dict)

    @property
    def total_items(self) -> int:
        return sum(len(items) for items in self.categories.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "generated_at": self.generated_at,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "source_status": [s.to_dict() for s in self.source_status],
            "categories": {
                cat: [item.to_dict() for item in items]
                for cat, items in self.categories.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DailyDigest:
        raw_cats = data.get("categories", {}) or {}
        return cls(
            date=str(data.get("date", "")),
            generated_at=str(data.get("generated_at", "")),
            llm_provider=str(data.get("llm_provider", "")),
            llm_model=str(data.get("llm_model", "")),
            source_status=[
                SourceStatus.from_dict(s) for s in (data.get("source_status") or [])
            ],
            categories={
                str(cat): [DigestItem.from_dict(i) for i in (items or [])]
                for cat, items in raw_cats.items()
            },
        )
