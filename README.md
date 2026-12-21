# 美国新闻摘要（us-news-digest）

每日自动收集 **Axios**（政商）、**TechCrunch / The Verge**（科技与 AI）、**CNBC**（美股大盘）四个权威信源的核心头条，通过大模型筛选去重并生成中文精炼摘要，以文件方式按日归档并发布为静态网页。

## 核心功能

- **三大精选频道**：政商信息（6 条）、科技信息（8 条）、美股信息（6 条），默认每日精选约 20 条核心要闻，拒绝信息灌水。
- **中文导读 + 原文直达**：每条新闻展示中文标题、80--140 字中文核心摘要、标签、重要度徽标、来源与北京时间，点击即可跳转原网站阅读全文。
- **零数据库文件存储**：按天保存在 `data/daily/YYYY-MM-DD.json`，配合 `data/index.json` 与 `data/seen.json` 实现历史回溯与跨日防重。
- **双协议 LLM 摘要**：同时支持 OpenAI 兼容协议（优先）与 Anthropic 兼容协议，并支持 `--no-llm` 规则降级模式。
- **静态站点与自动发布**：支持本地浏览（支持历史日期切换、分类过滤、关键词检索与亮暗主题），内置 GitHub Actions 定时抓取与 GitHub Pages 部署工作流。

## 快速开始

运行前提：Python 3.11+（已验证 Python 3.14），已配置 `OPENAI_API_KEY` 或 `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN`。

```bash
# 1. 复制环境变量模板并按需填入 API Key（如系统环境变量已配置可跳过）
copy .env.example .env

# 2. 抓取最新 RSS、生成中文摘要并构建静态网站
python run.py publish

# 3. 启动本地预览服务（默认 http://127.0.0.1:8080）
python run.py serve

# 或直接双击项目根目录的「美国新闻摘要控制台.exe」图形化启停服务、打开网页与更新新闻
```

如需重新编译桌面控制台（依赖 Windows 内置 .NET `csc.exe`，无需安装额外工具）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_launcher.ps1
```

## 使用说明

```bash
# 仅抓取与生成今日数据文件（不构建网页）
python run.py fetch

# 仅根据已有 data/ 重新生成 site/ 静态页面
python run.py build

# 指定日期抓取或重建
python run.py publish --date 2026-12-21

# 跳过 LLM 调用，使用规则筛选快速验证抓取与渲染链路
python run.py publish --no-llm

# 运行离线自动化测试
pytest tests/ -q
```

## 配置说明

- `config/sources.yaml`：维护 4 个官方 RSS 源地址、分类归属与请求头。
- `config/settings.yaml`：配置三大分类每日条数上限（默认 6 / 8 / 6）、时间窗口（24 小时）、去重阈值与默认模型参数。
- `.env`：配置 `LLM_PROVIDER`（`auto` / `openai` / `anthropic`）、`OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`、`ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN`、`ANTHROPIC_BASE_URL`、`ANTHROPIC_MODEL`。

## 相关文档

- [项目进度与验证](ROADMAP.md)
- [架构与数据契约](docs/architecture.md)
