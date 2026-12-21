"""命令行编排入口：fetch / build / publish / serve。"""

from __future__ import annotations

import argparse
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

from .config import load_categories, load_dotenv, load_settings, load_sources, project_root
from .models import CST, DailyDigest


def _today_cst() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d")


def _now_cst_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def run_fetch(
    root: Path,
    date_str: str | None = None,
    use_llm: bool = True,
) -> tuple[DailyDigest, Path]:
    from .deduper import filter_and_dedupe
    from .fetcher import fetch_all_sources
    from .storage import load_seen, save_daily_digest
    from .summarizer import curate_and_summarize_categories

    load_dotenv(root / ".env")
    settings = load_settings(root / "config" / "settings.yaml")
    categories = load_categories(settings)
    sources = load_sources(root / "config" / "sources.yaml")

    target_date = date_str or _today_cst()
    fetcher_cfg = settings.get("fetcher") or {}
    pipeline_cfg = settings.get("pipeline") or {}
    llm_cfg = settings.get("llm") or {}
    data_dir = root / "data"

    print(f"[1/4] 正在抓取 {len(sources)} 个官方 RSS 源（日期：{target_date}）...")
    raw_items, statuses = fetch_all_sources(
        sources=sources,
        timeout_seconds=int(fetcher_cfg.get("timeout_seconds", 15)),
        max_retries=int(fetcher_cfg.get("max_retries", 2)),
        max_workers=int(fetcher_cfg.get("max_workers", 5)),
    )
    for st in statuses:
        flag = "OK" if st.ok else "FAIL"
        detail = f"{st.fetched_count} 条" if st.ok else st.error
        print(f"  - [{flag}] {st.source_name} ({st.category}): {detail}")

    if not any(st.ok for st in statuses):
        raise RuntimeError("全部 RSS 信源均抓取失败，请检查网络连接或代理配置。")

    print("[2/4] 正在过滤时间窗口并去重...")
    seen_map = load_seen(data_dir)
    candidates_by_cat = filter_and_dedupe(
        items=raw_items,
        seen_map=seen_map,
        current_date=target_date,
        window_hours=int(pipeline_cfg.get("window_hours", 36)),
        similarity_threshold=float(pipeline_cfg.get("title_similarity_threshold", 0.62)),
        noise_keywords=list(pipeline_cfg.get("noise_keywords") or []),
    )
    for cat in categories:
        count = len(candidates_by_cat.get(cat.key) or [])
        print(f"  - {cat.name}: 候选 {count} 条（上限 {cat.max_items} 条）")

    mode_label = "LLM 精选与中文摘要" if use_llm else "规则降级筛选（--no-llm）"
    print(f"[3/4] 正在执行{mode_label}...")
    curated, provider, model = curate_and_summarize_categories(
        categories=categories,
        candidates_by_cat=candidates_by_cat,
        llm_cfg=llm_cfg,
        use_llm=use_llm,
    )

    digest = DailyDigest(
        date=target_date,
        generated_at=_now_cst_iso(),
        llm_provider=provider,
        llm_model=model,
        source_status=statuses,
        categories=curated,
    )

    print("[4/4] 正在写入按日 JSON 文件...")
    saved_path = save_daily_digest(
        digest=digest,
        data_dir=data_dir,
        seen_retention_days=int(pipeline_cfg.get("seen_retention_days", 7)),
    )
    print(
        f"完成：共精选 {digest.total_items} 条（引擎：{provider}/{model}），已保存至 {saved_path}"
    )
    return digest, saved_path


def run_build(root: Path) -> dict:
    from .builder import build_site

    settings = load_settings(root / "config" / "settings.yaml")
    categories = load_categories(settings)
    result = build_site(
        data_dir=root / "data",
        site_dir=root / "site",
        templates_dir=root / "templates",
        settings=settings,
        categories=categories,
    )
    print(
        f"站点构建完成：共生成 {result['pages_built']} 个页面，"
        f"最新日期 {result['latest_date'] or '无'}（{result['latest_total']} 条） -> {result['site_dir']}"
    )
    return result


def run_serve(root: Path, host: str = "127.0.0.1", port: int = 8080) -> None:
    site_dir = root / "site"
    if not (site_dir / "index.html").is_file():
        run_build(root)
    handler = partial(SimpleHTTPRequestHandler, directory=str(site_dir))
    server = ThreadingHTTPServer((host, port), handler)
    print(f"本地预览服务已启动：http://{host}:{port}/  （按 Ctrl+C 停止）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n预览服务已停止。")
    finally:
        server.server_close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="us-news-digest",
        description="美国核心资讯每日中文摘要生成与静态发布工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="抓取官方 RSS、精选并保存当日 JSON")
    p_fetch.add_argument("--date", help="指定归档日期（YYYY-MM-DD，默认北京时间今日）")
    p_fetch.add_argument("--no-llm", action="store_true", help="跳过大模型，使用规则降级筛选")

    sub.add_parser("build", help="根据 data/ 中的归档文件重新生成 site/ 静态站点")

    p_pub = sub.add_parser("publish", help="一键执行 fetch + build")
    p_pub.add_argument("--date", help="指定归档日期（YYYY-MM-DD，默认北京时间今日）")
    p_pub.add_argument("--no-llm", action="store_true", help="跳过大模型，使用规则降级筛选")

    p_srv = sub.add_parser("serve", help="启动本地静态预览服务")
    p_srv.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    p_srv.add_argument("--port", type=int, default=8080, help="监听端口（默认 8080）")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = project_root()

    if args.command == "fetch":
        run_fetch(root, date_str=args.date, use_llm=not args.no_llm)
        return 0
    if args.command == "build":
        run_build(root)
        return 0
    if args.command == "publish":
        run_fetch(root, date_str=args.date, use_llm=not args.no_llm)
        run_build(root)
        return 0
    if args.command == "serve":
        run_serve(root, host=args.host, port=args.port)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
