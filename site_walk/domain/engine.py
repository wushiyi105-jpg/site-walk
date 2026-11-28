"""现场问题状态：修前、复验、退回与未结。"""
from __future__ import annotations

from typing import Any

from ._base import DomainError, finish, list_section, rows, table_section


def run(fields: dict[str, Any]) -> dict[str, Any]:
    items = rows(str(fields.get("items", "")), ("area", "item", "level", "owner", "status", "photo"), "问题")
    checks = rows(str(fields.get("checks", "")), ("item", "result", "note"), "复验")
    ids = {r["item"] for r in items}
    latest: dict[str, dict[str, str]] = {}
    for c in checks:
        if c["item"] not in ids:
            raise DomainError(f"复验引用了未知问题：{c['item']}")
        latest[c["item"]] = c
    out, open_items = [], []
    for r in items:
        if r["status"] == "已修" and latest.get(r["item"], {}).get("result") == "pass":
            state = "已闭环"
        elif latest.get(r["item"], {}).get("result") == "fail":
            state = "复验退回"
            open_items.append(f"{r['item']} {r['area']}：{latest[r['item']]['note'] or '复验未通过'}")
        else:
            state = "未结"
            if r["status"] != "已修":
                open_items.append(f"{r['item']} {r['area']}：{r['owner']} 待修")
        out.append([r["area"], r["item"], r["level"], r["owner"], r["status"], r["photo"] or "缺图", state])
    status = "partial" if open_items else "ok"
    summary = f"{len(open_items)} 项未结，{len(items) - len(open_items)} 项已闭环。"
    sections = [table_section("逐项状态", ["区域", "问题", "等级", "责任人", "登记", "照片", "复验"], out),
                list_section("未结问题", open_items or ["现场已清。"] )]
    return finish(status, f"现场问题 · {len(items)} 项", summary,
                  [{"label": "问题", "value": str(len(items))}, {"label": "未结", "value": str(len(open_items)), "tone": "bad" if open_items else "good"},
                   {"label": "闭环", "value": str(len(items) - len(open_items))}],
                  sections, "未结问题.csv", ["area", "item", "level", "owner", "status", "photo", "result"], out)
