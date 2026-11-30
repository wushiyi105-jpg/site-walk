"""未结问题单的 CSV 与 Markdown 产物。"""

from __future__ import annotations

import csv
import io
from typing import Any, Iterable

from .walk import category_label, is_unresolved, severity_label, sort_items, status_label, summary

COLUMNS = [
    "问题编号",
    "区域",
    "位置",
    "问题",
    "分类",
    "等级",
    "责任人",
    "状态",
    "待修说明",
    "修前照片",
    "修后照片",
    "最近复验",
    "记录地址",
]


def item_row(item: dict[str, Any], locations: list[dict[str, Any]]) -> dict[str, str]:
    area_map = {str(row["id"]): row for row in locations}
    area = area_map.get(str(item.get("location_id") or ""), {})
    area_name = str(area.get("name") or "位置待确认")
    location_note = str(item.get("location_note") or "").strip()
    latest = item.get("last_inspection")
    if latest is None:
        candidate = item.get("last_event") or {}
        latest = candidate if candidate.get("kind") == "inspect" else {}
    latest = latest or {}
    return {
        "问题编号": str(item.get("id") or ""),
        "区域": f"{area.get('code', '—')} · {area_name}" if area else "位置待确认",
        "位置": location_note or "未填写位置备注",
        "问题": str(item.get("title") or ""),
        "分类": category_label(str(item.get("category") or "")),
        "等级": severity_label(str(item.get("severity") or "")),
        "责任人": str(item.get("owner") or ""),
        "状态": status_label(str(item.get("status") or "")),
        "待修说明": str(item.get("description") or ""),
        "修前照片": f"/media/{item['before_photo']}" if item.get("before_photo") else "缺图",
        "修后照片": f"/media/{item['after_photo']}" if item.get("after_photo") else "缺图",
        "最近复验": str(latest.get("note") or "尚无记录"),
        "记录地址": f"/app/items/{item['id']}",
    }


def unmatched_rows(items: Iterable[dict[str, Any]], locations: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [item_row(item, locations) for item in sort_items([row for row in items if is_unresolved(row)])]


def unresolved_csv(items: Iterable[dict[str, Any]], locations: list[dict[str, Any]]) -> str:
    rows = unmatched_rows(items, locations)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def unresolved_markdown(
    items: Iterable[dict[str, Any]],
    locations: list[dict[str, Any]],
    *,
    site: str,
    generated_at: str,
) -> str:
    rows = unmatched_rows(items, locations)
    counts = summary(items)
    lines = [
        "# 未结问题单",
        "",
        f"- 项目：{site}",
        f"- 生成时间：{generated_at}",
        (
            f"- 合计：{counts['total']} 项；未结 {counts['unresolved']} 项；"
            f"已闭环 {counts['closed']} 项；位置待确认 {counts['unlocated']} 项。"
        ),
        "",
        "| 编号 | 区域 | 问题 | 等级 | 责任人 | 状态 | 最近复验 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append("| {问题编号} | {区域} | {问题} | {等级} | {责任人} | {状态} | {最近复验} |".format(**row))
    lines += ["", "## 未结说明", ""]
    for row in rows:
        lines.append(f"### {row['问题编号']} · {row['问题']}")
        lines.append(f"- 位置：{row['位置']}")
        lines.append(f"- 说明：{row['待修说明']}")
        lines.append(f"- 修前：{row['修前照片']}；修后：{row['修后照片']}")
        lines.append(f"- 回看：{row['记录地址']}")
        lines.append("")
    if not rows:
        lines.append("现场已清，没有未结问题。")
    return "\n".join(lines) + "\n"
