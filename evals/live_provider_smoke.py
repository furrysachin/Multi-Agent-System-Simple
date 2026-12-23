"""Optional live Keenable smoke test; never prints credentials or page bodies."""
import json
import sys

from tools.keenable_tool import keenable_search_fetch


def main() -> int:
    result = keenable_search_fetch(
        "official Goa tourism department visitor information Goa India",
        max_results=2,
        fetch_limit=1,
        destination="Goa, India",
    )
    rows = result.get("results") or []
    report = {
        "provider": result.get("provider"),
        "status": result.get("status"),
        "search_results": len(rows),
        "fetched_pages": sum(bool(item.get("page_content")) for item in rows if isinstance(item, dict)),
        "source_urls": [
            item.get("url") for item in rows
            if isinstance(item, dict) and str(item.get("url", "")).startswith(("https://", "http://"))
        ],
        "note": result.get("note") or result.get("reason"),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if result.get("status") == "web_results" and rows else 1


if __name__ == "__main__":
    sys.exit(main())
