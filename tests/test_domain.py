from datetime import datetime, timezone

import pytest

from site_walk.domain.export import item_row, unmatched_rows
from site_walk.domain.walk import (
    DomainError,
    assign_location,
    fix_item,
    inspect_item,
    next_item_id,
    sort_items,
    summary,
    validate_new_item,
)

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
AREAS = [
    {"id": "area-a", "code": "A", "name": "大堂与前台", "floor": "1F"},
    {"id": "area-b", "code": "B", "name": "走廊与卫生间", "floor": "2F"},
]


def base_item(**changes):
    item = {
        "id": "SW-010",
        "title": "前台插座缺盖",
        "description": "前台左侧墙面插座只剩底盒。",
        "owner": "水电组",
        "category": "electrical",
        "severity": "medium",
        "status": "open",
        "location_id": "area-a",
        "location_note": "前台左侧",
        "before_photo": "before.jpg",
        "after_photo": "",
        "revision": 1,
        "last_event": None,
    }
    item.update(changes)
    return item


def test_validate_new_item_requires_location_clue_when_unlocated():
    payload = {
        "title": "后场踢脚线脱落",
        "description": "后场西侧门洞一段踢脚线翘起。",
        "owner": "项目经理",
        "category": "finish",
        "severity": "low",
        "location_id": "",
        "location_note": "",
    }
    with pytest.raises(DomainError, match="位置备注"):
        validate_new_item(payload, AREAS)

    payload["location_note"] = "后场西侧门洞，靠近消防栓箱"
    clean = validate_new_item(payload, AREAS)
    assert clean["location_id"] is None
    assert clean["location_note"] == "后场西侧门洞，靠近消防栓箱"


def test_validate_new_item_rejects_bad_enum_and_short_text():
    payload = {
        "title": "短",
        "description": "太短",
        "owner": "",
        "category": "unknown",
        "severity": "huge",
        "location_id": "area-a",
    }
    with pytest.raises(DomainError, match="至少 4 个字"):
        validate_new_item(payload, AREAS)

    payload.update(title="插座缺盖", description="前台插座只剩底盒，需要补装面板。", owner="水电组")
    with pytest.raises(DomainError, match="分类"):
        validate_new_item(payload, AREAS)


def test_fix_and_inspect_transitions_keep_evidence():
    fixed, event = fix_item(
        base_item(),
        after_photo="after.jpg",
        note="补装面板并通电测试，插座已恢复。",
        actor="水电组",
        now=NOW,
    )
    assert fixed["status"] == "fixed"
    assert fixed["revision"] == 2
    assert event["kind"] == "fix"
    assert event["evidence_photo"] == "after.jpg"

    with pytest.raises(DomainError, match="只有待复验"):
        inspect_item(base_item(), result="pass", note="通过", evidence_photo="", inspector="主管", now=NOW)

    closed, event = inspect_item(
        fixed, result="pass", note="现场复验通过", evidence_photo="after.jpg", inspector="主管", now=NOW
    )
    assert closed["status"] == "closed"
    assert closed["revision"] == 3
    assert event["result"] == "pass"

    with pytest.raises(DomainError, match="已闭环"):
        fix_item(closed, after_photo="again.jpg", note="再次修补", actor="水电组", now=NOW)


def test_failed_inspection_requires_reason_and_reopens_fix_cycle():
    fixed, _ = fix_item(base_item(), after_photo="after.jpg", note="已补装面板", actor="水电组", now=NOW)
    with pytest.raises(DomainError, match="退回必须"):
        inspect_item(fixed, result="fail", note="", evidence_photo="after.jpg", inspector="主管", now=NOW)

    rejected, event = inspect_item(
        fixed,
        result="fail",
        note="面板与墙面缝隙超过 2mm，需要重新收口。",
        evidence_photo="after.jpg",
        inspector="主管",
        now=NOW,
    )
    assert rejected["status"] == "rejected"
    assert event["result"] == "fail"
    again, _ = fix_item(rejected, after_photo="after-2.jpg", note="重新收口并补漆", actor="水电组", now=NOW)
    assert again["status"] == "fixed"


def test_assign_location_and_closed_lock():
    item = base_item(location_id=None, location_note="后场西侧门洞")
    located = assign_location(item, location_id="area-b", location_note="B 区后场西侧门洞", actor="巡检员", now=NOW)
    assert located["location_id"] == "area-b"
    assert located["revision"] == 2
    with pytest.raises(DomainError, match="已闭环"):
        assign_location(
            base_item(status="closed"), location_id="area-a", location_note="前台左侧", actor="巡检员", now=NOW
        )


def test_summary_sort_and_export_rows():
    items = [
        base_item(id="SW-002", status="open", severity="low"),
        base_item(id="SW-001", status="rejected", severity="high"),
        base_item(id="SW-003", status="closed", severity="medium"),
        base_item(id="SW-004", status="open", severity="high", location_id=None),
    ]
    counts = summary(items)
    assert counts == {
        "total": 4,
        "unresolved": 3,
        "open": 2,
        "fixed": 0,
        "rejected": 1,
        "closed": 1,
        "unlocated": 1,
        "high": 2,
    }
    assert [item["id"] for item in sort_items(items)][0] == "SW-001"

    rows = unmatched_rows(items, AREAS)
    assert {row["问题编号"] for row in rows} == {"SW-001", "SW-002", "SW-004"}
    closed_row = item_row(items[2], AREAS)
    assert closed_row["状态"] == "已闭环"
    assert "A · 大堂与前台" in closed_row["区域"]
    fixed_item = {
        **base_item(id="SW-005", status="fixed"),
        "last_event": {"kind": "fix", "note": "换了新合页"},
    }
    assert item_row(fixed_item, AREAS)["最近复验"] == "尚无记录"
    fixed_item["last_inspection"] = {"kind": "inspect", "note": "复验通过"}
    assert item_row(fixed_item, AREAS)["最近复验"] == "复验通过"


def test_next_item_id_ignores_invalid_suffix():
    assert next_item_id(["SW-001", "SW-009", "BAD"]) == "SW-010"
