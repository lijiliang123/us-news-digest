"""双协议 LLM 头条精选与中文摘要模块（OpenAI 兼容 + Anthropic 兼容 + 规则降级）。"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable

import httpx
from openai import OpenAI

from .config import resolve_proxy
from .models import CategoryConfig, DigestItem, RawItem, format_cst

SYSTEM_PROMPT = """你是一位资深财经与科技新闻主编，面向中文专业读者整理每日美国核心资讯简报。
你的任务是从候选新闻中筛选当天最值得关注的「主要信息」，并生成客观、克制、信息密度高的中文标题与中文摘要。

严格遵守以下规则：
1. 只输出合法的 JSON 对象，不要输出任何额外说明或 Markdown 解释文字。
2. 严禁编造原文未提及的数据、人物表态或结论；摘要必须严格依据给定的英文标题与导语。
3. 精选标准：优先宏观政策、监管变化、头部科技/AI 重大发布与融资、美股大盘异动、美联储与重磅财报；剔除琐碎花边、消费导购、重复报道。
4. 中文排版规范：中文与英文、中文与数字之间保留半角空格（如「OpenAI 发布新模型」），中文使用全角标点，破折号使用「--」。
5. 每条中文标题不超过 30 字，直出核心事实；中文摘要控制在 80--140 字，说清核心事件与关键影响；同时给出 2--3 句精炼英文摘要（summary_en，35--65 词，与中文摘要核心事实一致、忠实原文导语）。
6. 仅最重磅的 1--2 条标为 "headline"，其余标为 "featured"；每条附 1--3 个简短中文标签。"""


def build_category_user_prompt(
    category: CategoryConfig,
    candidates: list[RawItem],
) -> str:
    lines = [
        f"频道：{category.name}（{category.description}）",
        f"请从以下 {len(candidates)} 条候选中，最多精选 {category.max_items} 条当日最核心的主要新闻（按重要度从高到低排序）。",
        "若涉及多个来源（例如 TechCrunch 与 The Verge），请尽量兼顾不同来源的高价值信息，避免同一事件重复入选。",
        "",
        "候选列表：",
    ]
    for idx, item in enumerate(candidates):
        excerpt = item.summary_raw or "(无导语，仅依据标题客观概括)"
        lines.append(
            f"[{idx}] 来源={item.source_name} | 发布={item.published_at or '未知'}\n"
            f"标题: {item.title}\n"
            f"导语: {excerpt}\n"
        )
    lines.append(
        '请严格按如下 JSON 结构返回：\n'
        '{\n'
        '  "items": [\n'
        '    {\n'
        '      "idx": 0,\n'
        '      "title_zh": "中文精炼标题",\n'
        '      "summary_zh": "80--140 字中文核心摘要",\n'
        '      "summary_en": "2-3 concise English sentences summarizing the core event and impact.",\n'
        '      "importance": "headline",\n'
        '      "tags": ["标签1", "标签2"]\n'
        '    }\n'
        '  ]\n'
        '}'
    )
    return "\n".join(lines)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """容错解析 LLM 返回的 JSON（自动剥离 ```json 代码围栏）。"""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("LLM 返回内容为空")

    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    elif not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]

    parsed = json.loads(text)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        raise ValueError("LLM 返回 JSON 缺少 items 列表")
    return parsed


def _build_digest_items_from_llm(
    parsed: dict[str, Any],
    category: CategoryConfig,
    candidates: list[RawItem],
) -> list[DigestItem]:
    results: list[DigestItem] = []
    used_idx: set[int] = set()

    for entry in parsed.get("items", []):
        if not isinstance(entry, dict):
            continue
        try:
            idx = int(entry["idx"])
        except (KeyError, TypeError, ValueError):
            continue
        if idx < 0 or idx >= len(candidates) or idx in used_idx:
            continue

        title_zh = str(entry.get("title_zh", "")).strip()
        summary_zh = str(entry.get("summary_zh", "")).strip()
        if not title_zh or not summary_zh:
            continue

        importance = str(entry.get("importance", "featured")).strip().lower()
        if importance not in ("headline", "featured"):
            importance = "featured"

        raw_tags = entry.get("tags") or []
        tags = [str(t).strip() for t in raw_tags if str(t).strip()][:3]

        raw = candidates[idx]
        summary_en = str(entry.get("summary_en", "")).strip()
        if not summary_en:
            fallback_en = raw.summary_raw or raw.title
            summary_en = (
                fallback_en[:319].rstrip() + "…" if len(fallback_en) > 320 else fallback_en
            )
        used_idx.add(idx)
        results.append(
            DigestItem(
                id=raw.id,
                category=category.key,
                title_zh=title_zh,
                summary_zh=summary_zh,
                title_en=raw.title,
                summary_en=summary_en,
                url=raw.url,
                source_id=raw.source_id,
                source_name=raw.source_name,
                published_at=raw.published_at,
                published_cst=format_cst(raw.published_at),
                importance=importance,
                tags=tags,
            )
        )
        if len(results) >= category.max_items:
            break

    if not results and candidates:
        raise ValueError("LLM 未返回任何有效的精选条目")

    # 保证至少有 1 条头条标记（且最多 2 条）
    headline_count = sum(1 for r in results if r.importance == "headline")
    if headline_count == 0 and results:
        results[0].importance = "headline"
    elif headline_count > 2:
        seen_hl = 0
        for r in results:
            if r.importance == "headline":
                seen_hl += 1
                if seen_hl > 2:
                    r.importance = "featured"

    return results


def _call_openai_compatible(
    system_prompt: str,
    user_prompt: str,
    model: str,
    temperature: float,
    timeout_seconds: int,
) -> str:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未检测到 OPENAI_API_KEY 环境变量")
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or None
    proxy = resolve_proxy()

    http_client_kwargs: dict[str, Any] = {"timeout": httpx.Timeout(timeout_seconds)}
    if proxy:
        http_client_kwargs["proxy"] = proxy

    with httpx.Client(**http_client_kwargs) as http_client:
        client = OpenAI(api_key=api_key, base_url=base_url, http_client=http_client)
        kwargs: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        # 仅在官方或明确支持 JSON 模式的接口下尝试 response_format，失败则自动回退普通文本
        try:
            resp = client.chat.completions.create(
                **kwargs,
                response_format={"type": "json_object"},
            )
        except Exception:
            resp = client.chat.completions.create(**kwargs)
        content = resp.choices[0].message.content or ""
        return content


def _call_anthropic_compatible(
    system_prompt: str,
    user_prompt: str,
    model: str,
    temperature: float,
    timeout_seconds: int,
) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    auth_token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "").strip()
    if not api_key and not auth_token:
        raise RuntimeError("未检测到 ANTHROPIC_API_KEY 或 ANTHROPIC_AUTH_TOKEN 环境变量")

    base_url = (
        os.environ.get("ANTHROPIC_BASE_URL", "").strip().rstrip("/")
        or "https://api.anthropic.com"
    )
    endpoint = base_url if base_url.endswith("/v1/messages") else f"{base_url}/v1/messages"

    headers = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    if api_key:
        headers["x-api-key"] = api_key
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
        if not api_key:
            headers["x-api-key"] = auth_token

    payload = {
        "model": model,
        "max_tokens": 4096,
        "temperature": temperature,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    proxy = resolve_proxy()
    client_kwargs: dict[str, Any] = {"timeout": httpx.Timeout(timeout_seconds)}
    if proxy:
        client_kwargs["proxy"] = proxy

    with httpx.Client(**client_kwargs) as client:
        resp = client.post(endpoint, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    blocks = data.get("content") or []
    parts = [
        str(b.get("text", ""))
        for b in blocks
        if isinstance(b, dict) and b.get("type") == "text"
    ]
    return "\n".join(parts).strip()


def resolve_provider_chain(llm_cfg: dict[str, Any]) -> list[tuple[str, str]]:
    """根据环境变量与配置确定可用协议尝试顺序：[(provider, model), ...]。"""
    pref = (
        os.environ.get("LLM_PROVIDER", "").strip().lower()
        or str(llm_cfg.get("provider", "auto")).strip().lower()
    )
    openai_model = (
        os.environ.get("OPENAI_MODEL", "").strip()
        or str(llm_cfg.get("openai_model", "gpt-4o-mini"))
    )
    anthropic_model = (
        os.environ.get("ANTHROPIC_MODEL", "").strip()
        or str(llm_cfg.get("anthropic_model", "claude-3-5-haiku-latest"))
    )

    has_openai = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    has_anthropic = bool(
        os.environ.get("ANTHROPIC_API_KEY", "").strip()
        or os.environ.get("ANTHROPIC_AUTH_TOKEN", "").strip()
    )

    if pref == "openai":
        return [("openai", openai_model)]
    if pref == "anthropic":
        return [("anthropic", anthropic_model)]

    chain: list[tuple[str, str]] = []
    if has_openai:
        chain.append(("openai", openai_model))
    if has_anthropic:
        chain.append(("anthropic", anthropic_model))
    return chain


def summarize_by_rules(
    category: CategoryConfig,
    candidates: list[RawItem],
) -> list[DigestItem]:
    """规则降级精选（--no-llm 模式）：按来源均衡与时效选取头条，保留原文摘要。"""
    if not candidates:
        return []

    # 按来源轮询抽取，避免单一来源独占（例如 TechCrunch 与 The Verge 兼顾）
    by_source: dict[str, list[RawItem]] = {}
    for item in candidates:
        by_source.setdefault(item.source_id, []).append(item)

    selected: list[RawItem] = []
    source_keys = list(by_source.keys())
    idx = 0
    while len(selected) < category.max_items and any(by_source.values()):
        key = source_keys[idx % len(source_keys)]
        if by_source[key]:
            selected.append(by_source[key].pop(0))
        idx += 1

    results: list[DigestItem] = []
    for pos, raw in enumerate(selected):
        summary = raw.summary_raw or raw.title
        if len(summary) > 180:
            summary = summary[:179].rstrip() + "…"
        results.append(
            DigestItem(
                id=raw.id,
                category=category.key,
                title_zh=raw.title,
                summary_zh=f"【规则直出，未启用中文摘要】{summary}",
                title_en=raw.title,
                summary_en=summary,
                url=raw.url,
                source_id=raw.source_id,
                source_name=raw.source_name,
                published_at=raw.published_at,
                published_cst=format_cst(raw.published_at),
                importance="headline" if pos < 2 else "featured",
                tags=raw.tags_raw[:2] if raw.tags_raw else [raw.source_name],
            )
        )
    return results


def curate_and_summarize_categories(
    categories: list[CategoryConfig],
    candidates_by_cat: dict[str, list[RawItem]],
    llm_cfg: dict[str, Any],
    use_llm: bool = True,
    llm_caller: Callable[[str, str, str, str], str] | None = None,
) -> tuple[dict[str, list[DigestItem]], str, str]:
    """按三大分类完成头条精选与中文摘要。

    返回：(categories_dict, actual_provider, actual_model)
    """
    if not use_llm:
        out = {
            cat.key: summarize_by_rules(
                cat, (candidates_by_cat.get(cat.key) or [])[: cat.candidate_limit]
            )
            for cat in categories
        }
        return out, "rule_fallback", "none"

    chain = resolve_provider_chain(llm_cfg)
    if not chain and llm_caller is None:
        raise RuntimeError(
            "未配置任何可用的 LLM 密钥（OPENAI_API_KEY / ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN）。"
            "请先配置 .env，或使用 --no-llm 运行规则降级模式。"
        )
    if not chain and llm_caller is not None:
        chain = [("mock", "mock-model")]

    temperature = float(llm_cfg.get("temperature", 0.2))
    timeout_seconds = int(llm_cfg.get("timeout_seconds", 60))
    max_retries = int(llm_cfg.get("max_retries", 2))

    last_errors: list[str] = []
    for provider, model in chain:
        try:
            curated: dict[str, list[DigestItem]] = {}
            for cat in categories:
                pool = (candidates_by_cat.get(cat.key) or [])[: cat.candidate_limit]
                if not pool:
                    curated[cat.key] = []
                    continue
                user_prompt = build_category_user_prompt(cat, pool)
                cat_items: list[DigestItem] | None = None
                cat_err: Exception | None = None

                for attempt in range(max_retries + 1):
                    try:
                        if llm_caller is not None:
                            raw_resp = llm_caller(provider, model, SYSTEM_PROMPT, user_prompt)
                        elif provider == "openai":
                            raw_resp = _call_openai_compatible(
                                SYSTEM_PROMPT, user_prompt, model, temperature, timeout_seconds
                            )
                        elif provider == "anthropic":
                            raw_resp = _call_anthropic_compatible(
                                SYSTEM_PROMPT, user_prompt, model, temperature, timeout_seconds
                            )
                        else:
                            raise ValueError(f"不支持的 LLM 协议：{provider}")

                        parsed = extract_json_object(raw_resp)
                        cat_items = _build_digest_items_from_llm(parsed, cat, pool)
                        break
                    except Exception as exc:
                        cat_err = exc
                        if attempt < max_retries:
                            time.sleep(1.0 * (attempt + 1))

                if cat_items is None:
                    raise RuntimeError(f"分类 {cat.name} 摘要生成失败：{cat_err}") from cat_err
                curated[cat.key] = cat_items

            return curated, provider, model
        except Exception as exc:
            last_errors.append(f"[{provider}/{model}] {exc}")

    raise RuntimeError("所有 LLM 协议均调用失败：\n" + "\n".join(last_errors))
