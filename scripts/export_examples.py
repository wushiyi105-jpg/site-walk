"""生成可复核的未结问题导出样本（使用内置种子，不造假数据）。"""

import csv
import io
from pathlib import Path

from site_walk.adapters.db import init_db, store
from site_walk.app import service
from site_walk.domain.export import item_row

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "examples"


def _single_csv(item: dict) -> str:
    row = item_row(item, store.list_locations())
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(row), lineterminator="\n")
    writer.writeheader()
    writer.writerow(row)
    return out.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    init_db()
    service.ensure_demo()
    csv_text, markdown = service.export_rows()
    (OUT / "site-walk-unresolved.csv").write_text(csv_text, "utf-8")
    (OUT / "site-walk-unresolved.md").write_text(markdown, "utf-8")
    item = service.issue_detail("SW-003")
    assert item is not None
    (OUT / "site-walk-sw-003.csv").write_text(_single_csv(item), "utf-8")
    closed = service.issue_detail("SW-005")
    assert closed is not None
    (OUT / "site-walk-sw-005-closed.csv").write_text(_single_csv(closed), "utf-8")
    print(f"wrote exports to {OUT}")


if __name__ == "__main__":
    main()
