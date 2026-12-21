# 架构与数据契约

## 总体流水线

```text
[config/sources.yaml]
        │
        ▼
  1. Fetcher（并发抓取 4 个官方 RSS / Atom，单源容错）
        │
        ▼
  2. Deduper（24h 窗口 + URL 归一化 + 跨日 seen 防重 + 同日标题相似去重）
        │
        ▼
  3. Summarizer（按分类批量调用 LLM：精选头条 + 中文标题/摘要 + 严格 JSON 校验）
        │
        ▼
  4. Storage（幂等写入 data/daily/YYYY-MM-DD.json + 更新 index.json / seen.json）
        │
        ▼
  5. Builder（Jinja2 渲染 site/index.html、历史日期页及静态资源）
```

## 分类与信源映射

- `politics_business`（政商信息）：默认上限 6 条，主源 Axios。
- `tech`（科技信息）：默认上限 8 条，主源 TechCrunch + The Verge。
- `markets`（美股信息）：默认上限 6 条，主源 CNBC Markets + CNBC Top News。

## 文件存储契约

### `data/daily/YYYY-MM-DD.json`

```json
{
  "date": "2026-12-21",
  "generated_at": "2026-12-21T11:45:00+08:00",
  "llm_provider": "openai",
  "llm_model": "gpt-4o-mini",
  "source_status": [
    {
      "source_id": "axios",
      "source_name": "Axios",
      "category": "politics_business",
      "ok": true,
      "fetched_count": 100,
      "error": ""
    }
  ],
  "categories": {
    "politics_business": [],
    "tech": [],
    "markets": []
  }
}
```

每条 `DigestItem` 包含：

- `id`：规范化 URL 的短 SHA-256 指纹（12 位）
- `category`：`politics_business` | `tech` | `markets`
- `title_zh`：中文精炼标题（≤ 32 字）
- `summary_zh`：中文核心摘要（80--150 字，忠实原文导语）
- `title_en`：原始英文标题
- `summary_en`：英文核心摘要（2--3 句，用于英文视图切换；历史旧数据缺失时自动回退原文标题）
- `url`：原文直达链接（点击查看全文）
- `source_id` / `source_name`：来源标识与显示名
- `published_at`：ISO-8601 发布时间（UTC）
- `published_cst`：北京时间展示字符串（`MM-DD HH:MM`）
- `importance`：`headline`（头条）| `featured`（重点）
- `tags`：1--3 个中文主题标签

### `data/index.json`

记录所有已归档日期（倒序）、生成时间及三类条数统计，供前端历史日期导航与首页渲染使用。

### `data/seen.json`

记录近 7 天已收录文章的 `url_hash -> date`，避免跨天重复收录旧新闻；同日重跑允许刷新当日条目。
