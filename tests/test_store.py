from datetime import datetime, timedelta, timezone

import pytest

from site_walk.adapters.db import NotFound, RevisionConflict, _aware, business_now
from site_walk.adapters.media import sample_photo
from site_walk.app.service import workbench
from site_walk.domain.walk import DomainError


def test_seed_is_idempotent_and_has_expected_workbench(seeded):
    seeded.ensure_seed()
    snapshot = workbench()
    counts = snapshot["summary"]
    assert counts["total"] == 6
    assert counts["unresolved"] == 5
    assert counts["closed"] == 1
    assert counts["unlocated"] == 1
    assert counts["high"] == 2
    assert len(snapshot["locations"]) == 3
    assert snapshot["items"][0]["status"] == "rejected"
    assert snapshot["items"][0]["area_label"] == "B 区 · 走廊与卫生间"


def test_create_fix_and_inspect_round_trip(seeded):
    fields = {
        "title": "后场新增裂缝",
        "description": "后场西侧墙面出现一条竖向裂缝。",
        "owner": "土建组",
        "category": "finish",
        "severity": "medium",
        "location_id": "area-c",
        "location_note": "B1 仓库西侧墙面",
    }
    item = seeded.create_item(fields, sample_photo("sw-006-before.jpg"))
    assert item["id"] == "SW-007"
    assert item["status"] == "open"
    assert item["before_photo"] == "sw-006-before.jpg"

    fixed = seeded.record_fix(item["id"], sample_photo("sw-003-after.jpg"), "裂缝已修补。", "土建组", item["revision"])
    assert fixed["status"] == "fixed"
    assert fixed["revision"] == 2

    closed = seeded.record_inspection(
        item["id"], "pass", "复验通过，表面平整。", sample_photo("sw-005-after.jpg"), "主管", fixed["revision"]
    )
    assert closed["status"] == "closed"
    assert closed["revision"] == 3
    detail = seeded.get_item(item["id"])
    assert [event["kind"] for event in detail["events"]] == ["inspect", "fix"]


def test_revision_conflict_and_not_found(seeded):
    with pytest.raises(RevisionConflict):
        seeded.assign_location("SW-006", "area-c", "后场西侧门洞", "巡检员", 99)
    assert seeded.get_item("SW-999") is None
    with pytest.raises(NotFound):
        seeded.record_fix("SW-999", sample_photo("sw-006-before.jpg"), "不存在的记录", "巡检员", 1)


def test_closed_item_is_locked(seeded):
    with pytest.raises(DomainError, match="已闭环"):
        seeded.record_fix("SW-005", sample_photo("sw-005-after.jpg"), "再次提交", "仓储组", 2)


def test_media_rows_are_registered_for_seed(seeded):
    item = seeded.get_item("SW-003")
    phases = {asset["phase"] for asset in item["media"]}
    assert phases == {"before", "after"}
    assert all(asset["sha256"] for asset in item["media"])
    assert all(asset["thumb_name"].endswith("-thumb.jpg") for asset in item["media"])


def test_business_time_is_timezone_aware(seeded):
    assert business_now().tzinfo == timezone(timedelta(hours=8))


def test_draft_round_trip(seeded):
    saved = seeded.save_draft({"title": "后场踢脚线脱落", "category": "finish"}, "手填", "fake")
    draft = seeded.get_draft(saved["draft_id"])
    assert draft["fields"]["title"] == "后场踢脚线脱落"
    assert seeded.get_draft("none") is None


def test_datetime_helpers(seeded):
    naive = datetime(2026, 11, 30, 10, 0)
    assert _aware(naive).utcoffset().total_seconds() == 8 * 3600
    assert _aware(None)
