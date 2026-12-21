"""官方 RSS / Atom 并发抓取与标准 XML 解析（支持单源容错与系统代理）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup
import httpx

from .config import resolve_proxy
from .models import RawItem, SourceConfig, SourceStatus

ATOM_NS = "{http://www.w3.org/2005/Atom}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ncid",
    "guccounter",
    "guce_referrer",
    "guce_referrer_sig",
    "mod",
}


def normalize_url(url: str) -> str:
    """规范化文章 URL：剥离常见追踪参数、锚点与多余尾部斜杠。"""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            urlencode(kept_params, doseq=True),
            "",
        )
    )


def url_fingerprint(url: str) -> str:
    norm = normalize_url(url)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]


def clean_html_text(raw_html: str, max_chars: int = 800) -> str:
    """将 RSS 导语 HTML 转为紧凑纯文本并限制长度。"""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def parse_datetime_utc(raw: str) -> str:
    """解析 RFC-2822 或 ISO-8601 日期字符串，统一输出 UTC ISO-8601。"""
    val = (raw or "").strip()
    if not val:
        return ""
    # 优先尝试 ISO-8601
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        pass
    # 再尝试 RFC-2822（RSS pubDate 标准格式）
    try:
        dt = parsedate_to_datetime(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except Exception:
        return ""


def _first_text(elem: ET.Element, paths: list[str]) -> str:
    for path in paths:
        node = elem.find(path)
        if node is not None and node.text and node.text.strip():
            return node.text.strip()
    return ""


def _extract_atom_link(entry: ET.Element) -> str:
    links = entry.findall(f"{ATOM_NS}link")
    for link in links:
        rel = (link.attrib.get("rel") or "alternate").lower()
        href = (link.attrib.get("href") or "").strip()
        if rel == "alternate" and href:
            return href
    for link in links:
        href = (link.attrib.get("href") or "").strip()
        if href:
            return href
    return _first_text(entry, [f"{ATOM_NS}id"])


def parse_feed_xml(xml_bytes: bytes, source: SourceConfig) -> list[RawItem]:
    """解析 RSS 2.0 或 Atom 1.0 XML 字节流，返回 RawItem 列表。"""
    # 清理偶发 BOM 或前后空白
    cleaned = xml_bytes.lstrip(b"\xef\xbb\xbf \t\r\n")
    root = ET.fromstring(cleaned)
    items: list[RawItem] = []

    rss_entries = root.findall(".//item")
    if rss_entries:
        for node in rss_entries:
            title = clean_html_text(_first_text(node, ["title"]), max_chars=240)
            link = normalize_url(_first_text(node, ["link", "guid"]))
            if not title or not link:
                continue
            desc = _first_text(node, ["description", f"{CONTENT_NS}encoded"])
            pub = parse_datetime_utc(_first_text(node, ["pubDate", f"{DC_NS}date"]))
            author = _first_text(node, [f"{DC_NS}creator", "author"])
            tags = [
                (c.text or "").strip()
                for c in node.findall("category")
                if (c.text or "").strip()
            ][:5]
            items.append(
                RawItem(
                    id=url_fingerprint(link),
                    source_id=source.id,
                    source_name=source.name,
                    category=source.category,
                    title=title,
                    url=link,
                    summary_raw=clean_html_text(desc, max_chars=800),
                    published_at=pub,
                    author=author,
                    tags_raw=tags,
                    priority=source.priority,
                )
            )
        return items

    atom_entries = root.findall(f".//{ATOM_NS}entry")
    for node in atom_entries:
        title = clean_html_text(_first_text(node, [f"{ATOM_NS}title"]), max_chars=240)
        link = normalize_url(_extract_atom_link(node))
        if not title or not link:
            continue
        summary_raw = _first_text(node, [f"{ATOM_NS}summary", f"{ATOM_NS}content"])
        pub = parse_datetime_utc(
            _first_text(node, [f"{ATOM_NS}published", f"{ATOM_NS}updated"])
        )
        author = _first_text(node, [f"{ATOM_NS}author/{ATOM_NS}name"])
        tags = [
            (c.attrib.get("label") or c.attrib.get("term") or "").strip()
            for c in node.findall(f"{ATOM_NS}category")
            if (c.attrib.get("label") or c.attrib.get("term") or "").strip()
        ][:5]
        items.append(
            RawItem(
                id=url_fingerprint(link),
                source_id=source.id,
                source_name=source.name,
                category=source.category,
                title=title,
                url=link,
                summary_raw=clean_html_text(summary_raw, max_chars=800),
                published_at=pub,
                author=author,
                tags_raw=tags,
                priority=source.priority,
            )
        )
    return items


def fetch_single_source(
    source: SourceConfig,
    timeout_seconds: int = 15,
    max_retries: int = 2,
    proxy: str | None = None,
) -> tuple[list[RawItem], SourceStatus]:
    """抓取单个信源，带指数退避重试与错误隔离。"""
    last_error = ""
    client_kwargs: dict = {
        "timeout": httpx.Timeout(timeout_seconds),
        "follow_redirects": True,
        "headers": source.headers,
    }
    if proxy:
        client_kwargs["proxy"] = proxy

    for attempt in range(max_retries + 1):
        try:
            with httpx.Client(**client_kwargs) as client:
                resp = client.get(source.url)
                resp.raise_for_status()
                items = parse_feed_xml(resp.content, source)
            return items, SourceStatus(
                source_id=source.id,
                source_name=source.name,
                category=source.category,
                ok=True,
                fetched_count=len(items),
                error="",
            )
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < max_retries:
                time.sleep(0.8 * (attempt + 1))

    return [], SourceStatus(
        source_id=source.id,
        source_name=source.name,
        category=source.category,
        ok=False,
        fetched_count=0,
        error=last_error,
    )


def fetch_all_sources(
    sources: list[SourceConfig],
    timeout_seconds: int = 15,
    max_retries: int = 2,
    max_workers: int = 5,
) -> tuple[list[RawItem], list[SourceStatus]]:
    """并发抓取所有启用的信源，保持配置顺序返回状态列表。"""
    proxy = resolve_proxy()
    all_items: list[RawItem] = []
    status_by_id: dict[str, SourceStatus] = {}

    if not sources:
        return [], []

    workers = max(1, min(max_workers, len(sources)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(
                fetch_single_source,
                src,
                timeout_seconds,
                max_retries,
                proxy,
            ): src
            for src in sources
        }
        for future in as_completed(future_map):
            src = future_map[future]
            try:
                items, status = future.result()
            except Exception as exc:
                items = []
                status = SourceStatus(
                    source_id=src.id,
                    source_name=src.name,
                    category=src.category,
                    ok=False,
                    fetched_count=0,
                    error=f"{type(exc).__name__}: {exc}",
                )
            all_items.extend(items)
            status_by_id[src.id] = status

    ordered_statuses = [status_by_id[src.id] for src in sources if src.id in status_by_id]
    return all_items, ordered_statuses
