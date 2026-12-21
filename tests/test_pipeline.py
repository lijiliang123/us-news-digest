"""离线单元测试：覆盖 RSS/Atom 解析、去重过滤、LLM 精选校验、文件存储与静态站点渲染。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from us_news_digest.builder import build_site
from us_news_digest.config import load_categories, load_settings, project_root
from us_news_digest.deduper import filter_and_dedupe, title_similarity
from us_news_digest.fetcher import normalize_url, parse_feed_xml, url_fingerprint
from us_news_digest.models import (
    CategoryConfig,
    DailyDigest,
    DigestItem,
    RawItem,
    SourceConfig,
    SourceStatus,
)
from us_news_digest.storage import load_daily_digest, load_index, load_seen, save_daily_digest
from us_news_digest.summarizer import (
    curate_and_summarize_categories,
    extract_json_object,
    resolve_provider_chain,
)


SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Axios</title>
    <item>
      <title>White House unveils new AI export framework</title>
      <link>https://www.axios.com/2026/12/21/ai-export?utm_source=rss&amp;utm_medium=feed</link>
      <description><![CDATA[<p>The administration announced <b>new semiconductor rules</b> for global partners.</p>]]></description>
      <pubDate>Mon, 21 Dec 2026 02:30:00 GMT</pubDate>
      <category>Policy</category>
    </item>
    <item>
      <title>Sponsored: Best deals on holiday laptops</title>
      <link>https://www.axios.com/2026/12/21/deals</link>
      <description>Promo deals.</description>
      <pubDate>Mon, 21 Dec 2026 01:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>The Verge</title>
  <entry>
    <title>OpenAI launches next-generation reasoning model for developers</title>
    <link rel="alternate" href="https://www.theverge.com/2026/12/21/openai-reasoning?fbclid=123"/>
    <summary type="html">&lt;p&gt;OpenAI revealed a faster model with lower API pricing.&lt;/p&gt;</summary>
    <published>2026-12-21T01:15:00Z</published>
    <category term="AI"/>
  </entry>
</feed>
"""


def test_normalize_url_strips_tracking_params():
    raw = "https://TechCrunch.com/2026/12/21/ai-news/?utm_source=rss&id=42&fbclid=abc#section"
    assert normalize_url(raw) == "https://techcrunch.com/2026/12/21/ai-news?id=42"


def test_parse_rss_and_atom():
    rss_src = SourceConfig(id="axios", name="Axios", category="politics_business", url="https://api.axios.com/feed/")
    rss_items = parse_feed_xml(SAMPLE_RSS, rss_src)
    assert len(rss_items) == 2
    assert rss_items[0].url == "https://www.axios.com/2026/12/21/ai-export"
    assert "new semiconductor rules" in rss_items[0].summary_raw
    assert rss_items[0].published_at == "2026-12-21T02:30:00Z"

    atom_src = SourceConfig(id="the_verge", name="The Verge", category="tech", url="https://www.theverge.com/rss/index.xml")
    atom_items = parse_feed_xml(SAMPLE_ATOM, atom_src)
    assert len(atom_items) == 1
    assert atom_items[0].url == "https://www.theverge.com/2026/12/21/openai-reasoning"
    assert "lower API pricing" in atom_items[0].summary_raw
    assert atom_items[0].tags_raw == ["AI"]


def test_filter_and_dedupe_window_noise_seen_and_similarity():
    now = datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)
    recent = (now - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    old = (now - timedelta(hours=60)).isoformat().replace("+00:00", "Z")

    prev_url = "https://techcrunch.com/2026/12/20/already-covered"
    seen_map = {
        url_fingerprint(prev_url): "2026-12-20",
        url_fingerprint("https://techcrunch.com/2026/12/21/same-day"): "2026-12-21",
    }

    items = [
        RawItem(
            id="1", source_id="techcrunch", source_name="TechCrunch", category="tech",
            title="OpenAI launches next-generation reasoning model for developers",
            url="https://techcrunch.com/2026/12/21/same-day",
            summary_raw="Detailed TechCrunch report on the launch.",
            published_at=recent, priority=1,
        ),
        RawItem(
            id="2", source_id="the_verge", source_name="The Verge", category="tech",
            title="OpenAI launches next-generation reasoning model for developers today",
            url="https://www.theverge.com/2026/12/21/openai-dup",
            summary_raw="Shorter summary.",
            published_at=recent, priority=1,
        ),
        RawItem(
            id="3", source_id="techcrunch", source_name="TechCrunch", category="tech",
            title="Already covered yesterday story",
            url=prev_url,
            summary_raw="Should be skipped via seen_map.",
            published_at=recent, priority=1,
        ),
        RawItem(
            id="4", source_id="techcrunch", source_name="TechCrunch", category="tech",
            title="Very old story outside window",
            url="https://techcrunch.com/2026/12/18/old",
            summary_raw="Too old.",
            published_at=old, priority=1,
        ),
        RawItem(
            id="5", source_id="techcrunch", source_name="TechCrunch", category="tech",
            title="Sponsored: Best Deals on Headphones",
            url="https://techcrunch.com/2026/12/21/deals",
            summary_raw="Promo.",
            published_at=recent, priority=1,
        ),
    ]

    assert title_similarity(items[0].title, items[1].title) >= 0.62

    kept = filter_and_dedupe(
        items=items,
        seen_map=seen_map,
        current_date="2026-12-21",
        window_hours=36,
        similarity_threshold=0.62,
        noise_keywords=["sponsored", "best deals"],
        now_utc=now,
    )
    assert len(kept["tech"]) == 1
    assert kept["tech"][0].url == "https://techcrunch.com/2026/12/21/same-day"


def test_summarizer_mock_llm_binds_original_urls_and_validates():
    cats = [CategoryConfig(key="tech", name="科技信息", description="科技与 AI", max_items=2)]
    candidates = {
        "tech": [
            RawItem(
                id="aaa111", source_id="techcrunch", source_name="TechCrunch", category="tech",
                title="AI Chip Startup Raises $500M",
                url="https://techcrunch.com/2026/12/21/ai-chip",
                summary_raw="Startup raised $500M to build inference chips.",
                published_at="2026-12-21T01:00:00Z",
            ),
            RawItem(
                id="bbb222", source_id="the_verge", source_name="The Verge", category="tech",
                title="Apple Updates MacOS Privacy Controls",
                url="https://www.theverge.com/2026/12/21/apple-privacy",
                summary_raw="New permission prompts added.",
                published_at="2026-12-21T02:00:00Z",
            ),
        ]
    }

    def fake_caller(provider, model, sys_p, user_p):
        return """```json
        {
          "items": [
            {
              "idx": 0,
              "title_zh": "AI 芯片初创公司完成 5 亿美元融资",
              "summary_zh": "一家专注推理加速的 AI 芯片初创企业宣布完成 5 亿美元新一轮融资，将用于扩大下一代算力芯片量产与软件生态建设。",
              "summary_en": "An AI inference chip startup raised $500 million to scale next-generation silicon manufacturing and software tooling.",
              "importance": "headline",
              "tags": ["AI 芯片", "融资", "算力", "多余标签应被截断"]
            },
            {
              "idx": 99,
              "title_zh": "越界索引应被忽略",
              "summary_zh": "无效条目"
            },
            {
              "idx": 1,
              "title_zh": "苹果升级 macOS 隐私权限控制",
              "summary_zh": "苹果在新版系统中细化了第三方应用访问权限提示，进一步收紧后台数据读取边界。",
              "importance": "featured",
              "tags": ["苹果", "隐私"]
            }
          ]
        }
        ```"""

    curated, provider, model = curate_and_summarize_categories(
        categories=cats,
        candidates_by_cat=candidates,
        llm_cfg={"max_retries": 0},
        use_llm=True,
        llm_caller=fake_caller,
    )
    assert len(curated["tech"]) == 2
    assert curated["tech"][0].url == "https://techcrunch.com/2026/12/21/ai-chip"
    assert "raised $500 million" in curated["tech"][0].summary_en
    assert curated["tech"][0].tags == ["AI 芯片", "融资", "算力"]
    assert curated["tech"][0].importance == "headline"
    assert curated["tech"][1].url == "https://www.theverge.com/2026/12/21/apple-privacy"
    # idx=1 未返回 summary_en 时应自动回退原始英文导语
    assert "New permission prompts added." in curated["tech"][1].summary_en
    assert provider and model


def test_summarizer_rejects_invalid_json_and_missing_keys(monkeypatch):
    with pytest.raises(ValueError):
        extract_json_object("not a json object at all")

    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "LLM_PROVIDER"):
        monkeypatch.delenv(var, raising=False)
    assert resolve_provider_chain({"provider": "auto"}) == []

    cats = [CategoryConfig(key="markets", name="美股信息", description="美股", max_items=2)]
    with pytest.raises(RuntimeError, match="未配置任何可用的 LLM 密钥"):
        curate_and_summarize_categories(cats, {"markets": []}, {"provider": "auto"}, use_llm=True)


def test_summarizer_rule_fallback_balances_sources():
    cats = [CategoryConfig(key="tech", name="科技信息", description="科技", max_items=4)]
    candidates = {
        "tech": [
            RawItem(id=f"tc{i}", source_id="techcrunch", source_name="TechCrunch", category="tech",
                    title=f"TC Story {i}", url=f"https://tc.com/{i}", summary_raw="Body")
            for i in range(3)
        ] + [
            RawItem(id=f"vg{i}", source_id="the_verge", source_name="The Verge", category="tech",
                    title=f"Verge Story {i}", url=f"https://verge.com/{i}", summary_raw="Body")
            for i in range(3)
        ]
    }
    curated, provider, _ = curate_and_summarize_categories(cats, candidates, {}, use_llm=False)
    assert provider == "rule_fallback"
    sources = {item.source_id for item in curated["tech"]}
    assert sources == {"techcrunch", "the_verge"}


def test_storage_and_static_site_builder(tmp_path: Path):
    data_dir = tmp_path / "data"
    site_dir = tmp_path / "site"

    # 1. 空数据目录也能安全构建空态页
    root = project_root()
    settings = load_settings(root / "config" / "settings.yaml")
    categories = load_categories(settings)
    empty_res = build_site(data_dir, site_dir, root / "templates", settings, categories)
    assert empty_res["pages_built"] == 1
    assert (site_dir / "index.html").is_file()

    # 2. 保存两日归档并验证 index.json 排序、seen.json 清理与页面内容
    d_old = DailyDigest(
        date="2026-12-10",
        generated_at="2026-12-10T08:30:00+08:00",
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        source_status=[SourceStatus("axios", "Axios", "politics_business", True, 20)],
        categories={
            "politics_business": [
                DigestItem(
                    id="old111", category="politics_business",
                    title_zh="旧日期政策要闻", summary_zh="这是 12 月 10 日的政策摘要。",
                    title_en="Old Policy News", url="https://axios.com/old",
                    source_id="axios", source_name="Axios", published_at="2026-12-10T00:00:00Z",
                    importance="headline", tags=["政策"],
                )
            ],
            "tech": [],
            "markets": [],
        },
    )
    save_daily_digest(d_old, data_dir, seen_retention_days=7)

    d_new = DailyDigest(
        date="2026-12-21",
        generated_at="2026-12-21T08:30:00+08:00",
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        source_status=[
            SourceStatus("axios", "Axios", "politics_business", True, 30),
            SourceStatus("cnbc_markets", "CNBC Markets", "markets", False, 0, "Timeout"),
        ],
        categories={
            "politics_business": [
                DigestItem(
                    id="new222", category="politics_business",
                    title_zh="华盛顿发布最新人工智能监管指引",
                    summary_zh="美国监管机构公布 AI 合规评估框架，要求大型模型企业披露安全测试结果，对云服务与金融科技企业影响显著。",
                    title_en="Washington releases AI oversight guidance",
                    summary_en="US regulators unveiled an AI compliance framework requiring major model labs to disclose safety evaluations.",
                    url="https://www.axios.com/2026/12/21/ai-guidance",
                    source_id="axios", source_name="Axios", published_at="2026-12-21T00:20:00Z",
                    importance="headline", tags=["AI 监管", "政商"],
                )
            ],
            "tech": [],
            "markets": [],
        },
    )
    save_daily_digest(d_new, data_dir, seen_retention_days=7)

    loaded = load_daily_digest(data_dir, "2026-12-21")
    assert loaded is not None and loaded.total_items == 1

    idx = load_index(data_dir)
    assert [row["date"] for row in idx] == ["2026-12-21", "2026-12-10"]

    seen = load_seen(data_dir)
    assert "new222" in seen
    assert "old111" not in seen  # 超过 7 天已被清理

    res = build_site(data_dir, site_dir, root / "templates", settings, categories)
    assert res["pages_built"] == 3
    assert res["latest_date"] == "2026-12-21"
    assert (site_dir / ".nojekyll").is_file()
    assert (site_dir / "assets" / "style.css").is_file()
    assert (site_dir / "assets" / "app.js").is_file()
    assert (site_dir / "archive" / "2026-12-10.html").is_file()

    home_html = (site_dir / "index.html").read_text(encoding="utf-8")
    assert "华盛顿发布最新人工智能监管指引" in home_html
    assert "US regulators unveiled an AI compliance framework" in home_html
    assert 'id="langToggle"' in home_html
    assert "此网页由Thomas_ljl创建，This web is created by Thomas_ljl." in home_html
    assert 'href="https://www.axios.com/2026/12/21/ai-guidance"' in home_html
    assert 'target="_blank"' in home_html
    assert "CNBC Markets" in home_html  # 异常源提示已渲染
