"""时间窗口过滤、噪声剔除、跨日防重与同日热点标题去重。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import re

from .fetcher import normalize_url, url_fingerprint
from .models import RawItem

_STOPWORDS = {
    "the", "a", "an", "to", "of", "in", "for", "on", "and", "or", "is", "are",
    "with", "as", "at", "by", "from", "its", "it", "be", "that", "this", "new",
    "after", "over", "into", "about", "will", "says", "say",
}


def _tokenize_title(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (title or "").lower())
    return {w for w in words if len(w) >= 2 and w not in _STOPWORDS}


def title_similarity(title_a: str, title_b: str) -> float:
    """结合字符序列相似度与关键词 Jaccard，识别同事件跨媒体的重复报道。"""
    a = re.sub(r"\s+", " ", (title_a or "").lower()).strip()
    b = re.sub(r"\s+", " ", (title_b or "").lower()).strip()
    if not a or not b:
        return 0.0
    seq = SequenceMatcher(None, a, b).ratio()
    tok_a = _tokenize_title(a)
    tok_b = _tokenize_title(b)
    if tok_a and tok_b:
        jaccard = len(tok_a & tok_b) / len(tok_a | tok_b)
    else:
        jaccard = 0.0
    return max(seq, jaccard)


def _parse_iso_utc(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_noise(item: RawItem, noise_keywords: list[str]) -> bool:
    haystack = f"{item.title} {' '.join(item.tags_raw)}".lower()
    for kw in noise_keywords:
        if kw and kw.lower() in haystack:
            return True
    return False


def _sort_key(item: RawItem) -> tuple[int, float, int]:
    dt = _parse_iso_utc(item.published_at)
    ts = dt.timestamp() if dt else 0.0
    # 优先级高（数值小）优先，时间越新优先，导语越完整优先
    return (-item.priority, ts, len(item.summary_raw))


def filter_and_dedupe(
    items: list[RawItem],
    seen_map: dict[str, str],
    current_date: str,
    window_hours: int = 36,
    similarity_threshold: float = 0.62,
    noise_keywords: list[str] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, list[RawItem]]:
    """按分类过滤并去重，返回 {category_key: [RawItem, ...]}。"""
    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=window_hours)
    noise = noise_keywords or []

    # 先按时间倒序与优先级排序，确保更权威、更新的条目优先保留
    ordered = sorted(items, key=_sort_key, reverse=True)

    seen_urls: set[str] = set()
    kept_by_cat: dict[str, list[RawItem]] = {}

    for item in ordered:
        norm_url = normalize_url(item.url)
        if not norm_url or not item.title.strip():
            continue
        if _is_noise(item, noise):
            continue

        # 时间窗过滤（若源未提供发布时间则放行，依赖 seen_map 防重）
        dt = _parse_iso_utc(item.published_at)
        if dt is not None and dt < cutoff:
            continue

        # 跨日防重：若历史其他日期已收录则跳过；同一天重跑允许重新收录
        fp = url_fingerprint(norm_url)
        prev_date = seen_map.get(fp)
        if prev_date and prev_date != current_date:
            continue

        # 本批次 URL 精确去重
        if norm_url in seen_urls:
            continue

        # 同分类下标题相似度去重（如 TechCrunch 与 The Verge 同报一件大事）
        cat_bucket = kept_by_cat.setdefault(item.category, [])
        if any(
            title_similarity(item.title, existing.title) >= similarity_threshold
            for existing in cat_bucket
        ):
            continue

        seen_urls.add(norm_url)
        item.url = norm_url
        item.id = fp
        cat_bucket.append(item)

    return kept_by_cat
