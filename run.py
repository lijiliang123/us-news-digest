"""项目统一入口：支持 python run.py fetch / build / publish / serve。"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from us_news_digest.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
