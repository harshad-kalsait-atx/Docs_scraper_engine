"""Run the whole scraper:  python scrape.py "your keyword"   (or a keyword file)"""

import sys

from docs_scraper.core.errors import ConfigError

try:
    from docs_scraper.cli import main
except ConfigError as exc:
    sys.exit(f"Error: {exc}")

if __name__ == "__main__":
    raise SystemExit(main())
