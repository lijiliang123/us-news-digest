"""静态网站构建器：将 data/ 中的按日 JSON 渲染为 site/ 静态页面。"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import CategoryConfig, DailyDigest
from .storage import list_daily_digests

_WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
_WEEKDAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

_CATEGORY_EN = {
    "politics_business": (
        "Politics & Business",
        "Washington policy, regulation & political business (Axios)",
    ),
    "tech": (
        "Tech & AI",
        "Frontier AI, Silicon Valley & venture capital (TechCrunch / The Verge)",
    ),
    "markets": (
        "US Markets",
        "Wall Street, macro data, Fed & earnings (CNBC)",
    ),
}


def _format_date_label(date_str: str) -> str:
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        return f"{date_str} · {_WEEKDAYS_ZH[d.weekday()]}"
    except ValueError:
        return date_str


def _format_date_label_en(date_str: str) -> str:
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        return f"{date_str} · {_WEEKDAYS_EN[d.weekday()]}"
    except ValueError:
        return date_str


def _format_generated_at(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str[:16]


def build_site(
    data_dir: Path,
    site_dir: Path,
    templates_dir: Path,
    settings: dict[str, Any],
    categories: list[CategoryConfig],
) -> dict[str, Any]:
    """根据 data/daily/*.json 全量重建 site/ 静态站点。"""
    digests = list_daily_digests(data_dir)

    # 重建 site 目录，确保无陈旧构建残留
    if site_dir.exists():
        shutil.rmtree(site_dir)
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "archive").mkdir(parents=True, exist_ok=True)
    (site_dir / ".nojekyll").write_text("", encoding="utf-8")

    # 复制静态资源（CSS / JS）
    src_assets = templates_dir / "assets"
    dst_assets = site_dir / "assets"
    if src_assets.is_dir():
        shutil.copytree(src_assets, dst_assets)

    # 复制只读数据副本到 site/data/ 便于前端或外部脚本消费
    site_data_dir = site_dir / "data"
    site_data_dir.mkdir(parents=True, exist_ok=True)
    index_src = data_dir / "index.json"
    if index_src.is_file():
        shutil.copy2(index_src, site_data_dir / "index.json")
    else:
        (site_data_dir / "index.json").write_text(
            json.dumps({"updated_at": "", "dates": []}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("index.html")
    site_cfg = settings.get("site") or {}

    archive_dates = [
        {
            "date": d.date,
            "label": _format_date_label(d.date),
            "total": d.total_items,
        }
        for d in digests
    ]

    def _render_digest(digest: DailyDigest | None, is_home: bool) -> str:
        base_path = "./" if is_home else "../"
        sections = []
        for cat in categories:
            entries = (digest.categories.get(cat.key) or []) if digest is not None else []
            en_name, en_desc = _CATEGORY_EN.get(cat.key, (cat.name, cat.description))
            sections.append(
                {
                    "key": cat.key,
                    "name": cat.name,
                    "name_en": en_name,
                    "description": cat.description,
                    "description_en": en_desc,
                    "entries": entries,
                }
            )

        ok_sources = (
            sum(1 for s in digest.source_status if s.ok) if digest is not None else 0
        )
        total_sources = len(digest.source_status) if digest is not None else 0
        failed_sources = (
            [s for s in digest.source_status if not s.ok] if digest is not None else []
        )

        return template.render(
            site=site_cfg,
            base_path=base_path,
            is_home=is_home,
            digest=digest,
            date_label=_format_date_label(digest.date) if digest else "暂无归档",
            date_label_en=_format_date_label_en(digest.date) if digest else "No Archive",
            generated_label=_format_generated_at(digest.generated_at) if digest else "",
            sections=sections,
            archive_dates=archive_dates,
            current_date=digest.date if digest else "",
            ok_sources=ok_sources,
            total_sources=total_sources,
            failed_sources=failed_sources,
        )

    # 渲染每个历史日期页面
    for digest in digests:
        html = _render_digest(digest, is_home=False)
        (site_dir / "archive" / f"{digest.date}.html").write_text(html, encoding="utf-8")
        (site_data_dir / f"{digest.date}.json").write_text(
            json.dumps(digest.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # 渲染首页（最新一天）
    latest = digests[0] if digests else None
    home_html = _render_digest(latest, is_home=True)
    (site_dir / "index.html").write_text(home_html, encoding="utf-8")

    return {
        "pages_built": len(digests) + 1,
        "latest_date": latest.date if latest else "",
        "latest_total": latest.total_items if latest else 0,
        "site_dir": str(site_dir),
    }
