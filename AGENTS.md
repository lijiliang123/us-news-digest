# us-news-digest 项目规范

## 项目定位与核心功能

面向每日高频资讯速览场景的美国核心新闻中文摘要网站，采用 Python 抓取精选管道 + 按日 JSON 文件存储 + 零构建静态站点（Jinja2 + 原生 HTML/CSS/JS），无需数据库。

- 定向收集 4 个官方 RSS 源的每日核心头条：政商信息（Axios）、科技信息（TechCrunch / The Verge）、美股信息（CNBC Markets / Top News）。
- 基于双协议 LLM（优先 OpenAI 兼容，支持 Anthropic 兼容）完成重要度筛选、同题去重与中文精炼摘要，每条均附原文直达链接。
- 按日期归档至 `data/daily/YYYY-MM-DD.json`，渲染输出至 `site/`，支持本地 HTTP 预览与 GitHub Actions / Pages 自动定时发布。

## 核心目录结构

```text
美国新闻摘要/
├── config/                    # 信源 RSS 注册表与精选/模型阈值配置
├── src/us_news_digest/        # 核心包：抓取、去重、摘要、文件存储、静态构建与 CLI
├── templates/                 # Jinja2 页面模板与原生 CSS / JS 资源
├── scripts/                   # 桌面控制台源码与 Windows 编译脚本
├── data/                      # 文件存储真源（daily/YYYY-MM-DD.json、index.json、seen.json）
├── site/                      # 生成的静态网站目录（不入 Git，由构建命令产出）
├── tests/                     # 离线 Mock RSS / LLM、去重、存储与构建测试
├── .github/workflows/         # GitHub Actions 每日定时抓取与 GitHub Pages 部署
└── docs/                      # 现行架构与数据契约文档
```

## 文档入口

- 项目说明与使用手册：`README.md`
- 当前进度与验证快照：`ROADMAP.md`
- 架构与数据契约：`docs/architecture.md`

## 约定与注意事项

- 工具与风格：优先使用标准库与项目已有依赖（`httpx`、`Jinja2`、`PyYAML`、`beautifulsoup4`、`openai`），不引入额外重型框架或数据库；RSS / Atom 解析使用标准库 XML + BeautifulSoup，兼容 Python 3.14。
- 标杆与禁区：`data/daily/YYYY-MM-DD.json` 是唯一内容真源；`site/` 为自动生成产物，严禁手工修改 `site/` 中的文件。
- 常见雷区：TechCrunch 官方 RSS 对裸 `Mozilla/5.0` User-Agent 会返回 403，而 CNBC 官方 RSS 对 `Feedfetcher-Google` 会返回 403，须在 `config/sources.yaml` 中按源分别配置请求头；Windows 下 `httpx` 默认不读取系统代理，须通过 `config.resolve_proxy()` 兼容系统代理；跨天重跑时依赖 `data/seen.json` 防止旧闻重复上榜。

## 项目红线

- **内容保真与版权边界**：中文摘要严格基于官方 RSS 标题与导语生成，严禁编造数据或夸大事实；不抓取、不存储原文全文，不绕过付费墙或反爬验证，所有条目一律通过原文链接跳转源站阅读全文。
- **单源隔离容错**：4 个信源相互独立，单源超时或 403/5xx 时跳过并记录状态告警，不得拖垮其余分类生成或伪造内容。
- **密钥隔离**：API Key 仅通过 `.env` 或系统环境变量注入，严禁写入代码、`config/`、`data/` 或 Git 历史。
- **验收门禁**：核心逻辑改动须通过离线 `pytest`；前端样式或模板改动须在本地渲染实际截图并目检通过后再交付。

## GitHub 配置

- 远程仓库：`origin` → `https://github.com/lijiliang123/us-news-digest.git`（Public，支持 GitHub Pages）；本地 `main` 跟踪 `origin/main`。

## 常用命令与验证

日常运行（拉取并精选今日新闻 + 重建静态网站）：

```bash
python run.py publish
```

仅重建静态站点 / 本地预览：

```bash
python run.py build
python run.py serve --port 8080
```

无 LLM 规则降级试跑（便于离线或无 Key 时排障）：

```bash
python run.py publish --no-llm
```

定向与全量测试验证：

```bash
pytest tests/ -q
```
