# us-news-digest ROADMAP

> 本项目进度快照源；同一事项只留一个当前状态，历史「下一步」不构成授权。

## 当前阶段

首版（v0.1）已完成开发、测试与真实信源端到端验收，可本地运行或推送至 GitHub 启用 Pages 自动定时发布。

## 进行中

- 无

## 待办

- 按需配置独立 GitHub 仓库与 Secrets，启用 GitHub Pages 每日自动定时发布。
- 按实际阅读体验微调跨频道同题去重策略（如 mega-news 是否允许在多个频道同时出现）。

## 阻塞与待确认

- 无

## 最近完成

- 2026-12-21 16:58：新增中英文一键切换功能（`summary_en` 双语摘要字段 + 顶部「中文 / EN」按钮 + 全页面双语标签切换 + 本地偏好记忆），并在页面底部增加署名「此网页由Thomas_ljl创建，This web is created by Thomas_ljl.」。
- 2026-12-21 16:09：新增原生 Windows 桌面控制台 `美国新闻摘要控制台.exe`（19.5 KB，C# WinForms 源码位于 `scripts/NewsDigestLauncher.cs`，编译脚本 `scripts/build_launcher.ps1`），支持图形化启停服务、自定义端口、一键打开网页、实时日志更新今日新闻，以及 `--start` / `--stop` / `--status` 命令行控制；同步优化 `cli.py` 延迟导入，大幅加快 `serve` 启动速度。
- 2026-12-21 12:04：完成 v0.1 全部核心功能落地，包含 4 站点 5 路官方 RSS 抓取与按源请求头适配、时间窗与相似标题去重、双协议 LLM（OpenAI 兼容优先 + Anthropic 兼容自动切换）精选摘要、按日 JSON 文件存储、现代财经简报静态站点及 GitHub Actions / Pages 部署工作流。
- 2026-12-21 11:36：完成项目骨架初始化（Git `main` 分支、`.gitignore`、`.env.example`、`pyproject.toml`、`AGENTS.md`、`README.md`、`ROADMAP.md`、`docs/architecture.md`）。

## 最近验证

- 2026-12-21 16:58：`pytest tests/ -q` 7 项测试全过（含 `summary_en` 校验、缺省回退与底部署名断言）；重跑 `python run.py publish` 生成 19 条双语摘要；无头 Edge 分别渲染 `?lang=zh` 与 `?lang=en` 整页截图目检通过。
- 2026-12-21 16:09：实测 `美国新闻摘要控制台.exe` 全生命周期（`--start` 退出码 0 → `http://127.0.0.1:8080/` 返回 HTTP 200 → `--stop` 精准结束对应 Python 进程并清理 PID 文件 → `--status` 返回 3）；实拍 WinForms 窗体渲染截图目检通过（已修复右对齐锚点与禁用态按钮配色）；`pytest tests/ -q` 7 项全部通过。
- 2026-12-21 12:04：离线单元测试 `pytest tests/ -q` 7 项全部通过（1 条既有 anyio SyntaxWarning）；真实 `python run.py publish` 5/5 信源全部 200 成功（Axios 100 / TechCrunch 20 / The Verge 10 / CNBC Markets 30 / CNBC Top 30），自动切换 Anthropic 协议精选 20 条中文摘要（政商 6 / 科技 8 / 美股 6）；本地 HTTP + 无头 Edge 实际渲染截图目检通过，已修复 Jinja2 字典 `.items` 冲突、CNBC 请求头 403 与 favicon 404。
