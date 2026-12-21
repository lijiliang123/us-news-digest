"""配置加载、.env 读取与代理自动发现（兼容 Windows 系统代理）。"""

from __future__ import annotations

import os
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from .models import CategoryConfig, SourceConfig


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_dotenv(env_path: Path | None = None) -> None:
    """轻量读取 .env 文件，仅补充尚未在系统环境中设置的非空键值。"""
    path = env_path or (project_root() / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value


def resolve_proxy() -> str | None:
    """优先使用环境变量代理，其次回退读取系统代理（兼容 Windows WinINET）。"""
    for env_key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    try:
        sys_proxies = urllib.request.getproxies()
    except Exception:
        return None
    for key in ("https", "http"):
        val = (sys_proxies.get(key) or "").strip()
        if val:
            if "://" not in val:
                val = f"http://{val}"
            return val
    return None


def load_settings(settings_path: Path | None = None) -> dict[str, Any]:
    path = settings_path or (project_root() / "config" / "settings.yaml")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data


def load_categories(settings: dict[str, Any]) -> list[CategoryConfig]:
    cats = []
    for row in settings.get("categories", []):
        cats.append(
            CategoryConfig(
                key=str(row["key"]),
                name=str(row["name"]),
                description=str(row.get("description", "")),
                max_items=int(row.get("max_items", 6)),
                candidate_limit=int(row.get("candidate_limit", 25)),
            )
        )
    return cats


def load_sources(sources_path: Path | None = None) -> list[SourceConfig]:
    path = sources_path or (project_root() / "config" / "sources.yaml")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    default_headers = {
        str(k): str(v) for k, v in (data.get("default_headers") or {}).items()
    }
    sources: list[SourceConfig] = []
    for row in data.get("sources", []):
        if not row.get("enabled", True):
            continue
        merged_headers = dict(default_headers)
        for k, v in (row.get("headers") or {}).items():
            merged_headers[str(k)] = str(v)
        sources.append(
            SourceConfig(
                id=str(row["id"]),
                name=str(row["name"]),
                category=str(row["category"]),
                url=str(row["url"]),
                enabled=bool(row.get("enabled", True)),
                priority=int(row.get("priority", 1)),
                headers=merged_headers,
            )
        )
    return sources
