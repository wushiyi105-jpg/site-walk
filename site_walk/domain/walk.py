"""Site Walk 领域规则：问题登记、修后提交、复验与区域汇总。

这一层只接收已经取出的字典，不导入 Web、数据库或模型 SDK。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

STATUS_LABELS = {
    "open": "待修",
    "fixed": "待复验",
    "rejected": "复验退回",
    "closed": "已闭环",
}
STATUS_TONES = {"open": "warn", "fixed": "info", "rejected": "bad", "closed": "good"}

SEVERITY_LABELS = {"high": "高", "medium": "中", "low": "低"}
SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}

CATEGORY_LABELS = {
    "electrical": "水电",
    "plumbing": "给排水",
    "finish": "装饰",
    "fire": "消防",
    "other": "其他",
}

UNRESOLVED_STATUSES = {"open", "fixed", "rejected"}
FIXABLE_STATUSES = {"open", "rejected", "fixed"}


class DomainError(ValueError):
    """用户可纠正的业务错误。"""


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def status_tone(status: str) -> str:
    return STATUS_TONES.get(status, "muted")


def severity_label(value: str) -> str:
    return SEVERITY_LABELS.get(value, value)


def category_label(value: str) -> str:
    return CATEGORY_LABELS.get(value, value)


def is_unresolved(item: dict[str, Any]) -> bool:
    return item.get("status") in UNRESOLVED_STATUSES


def next_item_id(existing_ids: Iterable[str], prefix: str = "SW") -> str:
    highest = 0
    for item_id in existing_ids:
        _, _, number = str(item_id).partition("-")
        if number.isdigit():
            highest = max(highest, int(number))
    return f"{prefix}-{highest + 1:03d}"


def validate_new_item(payload: dict[str, Any], locations: list[dict[str, Any]]) -> dict[str, Any]:
    """把登记表单变成可保存的问题。位置不明时保留待定位状态。"""
    title = _text(payload.get("title"), 80)
    description = _text(payload.get("description"), 600)
    owner = _text(payload.get("owner"), 40)
    category = str(payload.get("category") or "other").strip()
    severity = str(payload.get("severity") or "medium").strip()
    location_id = str(payload.get("location_id") or "").strip()
    location_note = _text(payload.get("location_note"), 160)

    if len(title) < 4:
        raise DomainError("问题描述至少 4 个字，写清哪里出了什么问题。")
    if len(description) < 8:
        raise DomainError("补充说明至少 8 个字，写清现象和判断依据。")
    if not owner:
        raise DomainError("请填写责任人。")
    if category not in CATEGORY_LABELS:
        raise DomainError("问题分类不在可选范围内。")
    if severity not in SEVERITY_LABELS:
        raise DomainError("等级只能是高、中、低。")
    known_locations = {str(row["id"]) for row in locations}
    if location_id and location_id not in known_locations:
        raise DomainError("所选区域不存在，请刷新后重选。")
    if not location_id and len(location_note) < 4:
        raise DomainError("位置不清时，请在位置备注里写清现场线索。")

    return {
        "title": title,
        "description": description,
        "owner": owner,
        "category": category,
        "severity": severity,
        "location_id": location_id or None,
        "location_note": location_note,
    }


def fix_item(
    item: dict[str, Any],
    *,
    after_photo: str,
    note: str,
    actor: str,
    now: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """提交修后证据，进入待复验。退回项可重新提交，闭环项锁定。"""
    if item.get("status") == "closed":
        raise DomainError("该问题已闭环，不能重新提交修后证据。")
    if item.get("status") not in FIXABLE_STATUSES:
        raise DomainError("当前状态不能提交修后证据。")
    if not after_photo:
        raise DomainError("请上传修后照片。")
    clean_note = _text(note, 300)
    if len(clean_note) < 4:
        raise DomainError("请写清这次修了什么，至少 4 个字。")
    updated = {
        **item,
        "status": "fixed",
        "after_photo": after_photo,
        "revision": int(item.get("revision", 0)) + 1,
        "updated_at": now,
    }
    event = {
        "kind": "fix",
        "result": "fixed",
        "note": clean_note,
        "evidence_photo": after_photo,
        "inspector": _text(actor, 40) or "现场人员",
        "created_at": now,
    }
    return updated, event


def inspect_item(
    item: dict[str, Any],
    *,
    result: str,
    note: str,
    evidence_photo: str,
    inspector: str,
    now: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """复验只认当前问题的修后证据；不合格退回，不自动关闭。"""
    if item.get("status") != "fixed":
        raise DomainError("只有待复验的问题才能登记复验结论。")
    if result not in {"pass", "fail"}:
        raise DomainError("复验结论只能是通过或退回。")
    clean_note = _text(note, 300)
    if result == "fail" and len(clean_note) < 4:
        raise DomainError("复验退回必须写清不合格原因，至少 4 个字。")
    if result == "pass" and len(clean_note) < 2:
        clean_note = "现场复验通过"
    updated = {
        **item,
        "status": "closed" if result == "pass" else "rejected",
        "revision": int(item.get("revision", 0)) + 1,
        "updated_at": now,
    }
    event = {
        "kind": "inspect",
        "result": result,
        "note": clean_note,
        "evidence_photo": evidence_photo,
        "inspector": _text(inspector, 40) or "复验人",
        "created_at": now,
    }
    return updated, event


def assign_location(
    item: dict[str, Any],
    *,
    location_id: str,
    location_note: str,
    actor: str,
    now: datetime,
) -> dict[str, Any]:
    """位置不清的问题补到区域；不改变修复状态。"""
    if item.get("status") == "closed":
        raise DomainError("已闭环问题不能再改区域。")
    if not location_id:
        raise DomainError("请选择确认后的区域。")
    note = _text(location_note, 160)
    if len(note) < 4:
        raise DomainError("请补充现场定位说明，至少 4 个字。")
    return {
        **item,
        "location_id": location_id,
        "location_note": note,
        "revision": int(item.get("revision", 0)) + 1,
        "updated_at": now,
    }


def sort_items(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rank = {"rejected": 0, "open": 1, "fixed": 2, "closed": 3}
    return sorted(
        items,
        key=lambda item: (
            rank.get(str(item.get("status")), 9),
            -SEVERITY_ORDER.get(str(item.get("severity")), 0),
            str(item.get("id") or ""),
        ),
    )


def summary(items: Iterable[dict[str, Any]]) -> dict[str, int]:
    rows = list(items)
    counts = {
        "total": len(rows),
        "unresolved": 0,
        "open": 0,
        "fixed": 0,
        "rejected": 0,
        "closed": 0,
        "unlocated": 0,
        "high": 0,
    }
    for item in rows:
        status = str(item.get("status") or "")
        if status in counts:
            counts[status] += 1
        if is_unresolved(item):
            counts["unresolved"] += 1
        if not item.get("location_id"):
            counts["unlocated"] += 1
        if item.get("severity") == "high" and is_unresolved(item):
            counts["high"] += 1
    return counts


def area_stats(items: Iterable[dict[str, Any]], locations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = list(items)
    result: list[dict[str, Any]] = []
    for location in locations:
        scoped = [row for row in rows if str(row.get("location_id") or "") == str(location["id"])]
        counts = summary(scoped)
        result.append(
            {
                **location,
                "counts": counts,
                "unresolved_items": sort_items([row for row in scoped if is_unresolved(row)])[:3],
                "closed_items": sort_items([row for row in scoped if row.get("status") == "closed"])[:2],
            }
        )
    return result
