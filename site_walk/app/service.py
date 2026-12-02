"""应用用例：把领域规则、持久化和页面需要的数据装配起来。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from site_walk.adapters.db import store
from site_walk.domain.export import unresolved_csv, unresolved_markdown
from site_walk.domain.walk import (
    area_stats,
    category_label,
    is_unresolved,
    severity_label,
    sort_items,
    status_label,
    status_tone,
    summary,
)


def _decorate(item: dict[str, Any]) -> dict[str, Any]:
    result = dict(item)
    result["status_label"] = status_label(str(item.get("status") or ""))
    result["status_tone"] = status_tone(str(item.get("status") or ""))
    result["category_label"] = category_label(str(item.get("category") or ""))
    result["severity_label"] = severity_label(str(item.get("severity") or ""))
    result["area_label"] = (
        f"{item.get('area_code', '')} 区 · {item.get('area_name', '')}".strip(" ·")
        if item.get("location_id")
        else "位置待确认"
    )
    result["before_url"] = f"/media/{item['before_photo']}" if item.get("before_photo") else ""
    result["after_url"] = f"/media/{item['after_photo']}" if item.get("after_photo") else ""
    assets = item.get("media", [])
    result["before_asset"] = next((asset for asset in assets if asset.get("phase") == "before"), None)
    result["after_asset"] = next((asset for asset in reversed(assets) if asset.get("phase") == "after"), None)
    if result["before_asset"]:
        result["thumb_before_url"] = f"/media/{result['before_asset']['thumb_name']}"
    else:
        result["thumb_before_url"] = result["before_url"]
    if result["after_asset"]:
        result["thumb_after_url"] = f"/media/{result['after_asset']['thumb_name']}"
    else:
        result["thumb_after_url"] = result["after_url"]
    events = []
    for event in item.get("events", []):
        detail = dict(event)
        kind = str(event.get("kind") or "")
        result_value = str(event.get("result") or "")
        if kind == "fix":
            detail["label"] = "修后提交"
            detail["tone"] = "info"
        elif result_value == "pass":
            detail["label"] = "复验通过"
            detail["tone"] = "good"
        elif result_value == "fail":
            detail["label"] = "复验退回"
            detail["tone"] = "bad"
        else:
            detail["label"] = "复验"
            detail["tone"] = "muted"
        detail["evidence_url"] = f"/media/{event['evidence_photo']}" if event.get("evidence_photo") else ""
        events.append(detail)
    result["events"] = events
    result["last_event"] = events[0] if events else None
    result["last_inspection"] = next((event for event in events if event.get("kind") == "inspect"), None)
    return result


def ensure_demo() -> None:
    store.ensure_seed()


def _apply_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**card, "unresolved_items": [_decorate(item) for item in card["unresolved_items"]]} for card in cards]


def workbench(query: str = "", area_id: str = "", status: str = "") -> dict[str, Any]:
    walk = store.get_walk()
    locations = store.list_locations()
    all_items = [_decorate(item) for item in store.list_items()]
    filtered = sort_items([_decorate(item) for item in store.list_items(area_id=area_id, status=status, query=query)])
    cards = _apply_cards(area_stats(all_items, locations))
    unlocated = [item for item in all_items if is_unresolved(item) and not item.get("location_id")]
    recent = []
    for event in store.recent_events(6):
        item = store.get_item(str(event["item_id"]))
        if item:
            recent.append(
                {
                    **event,
                    "title": item["title"],
                    "status_label": status_label(str(item["status"])),
                    "item_url": f"/app/items/{item['id']}",
                    "evidence_url": f"/media/{event['evidence_photo']}" if event.get("evidence_photo") else "",
                    "label": "修后提交"
                    if event.get("kind") == "fix"
                    else ("复验通过" if event.get("result") == "pass" else "复验退回"),
                    "tone": "good"
                    if event.get("result") == "pass"
                    else ("bad" if event.get("result") == "fail" else "info"),
                }
            )
    return {
        "walk": walk,
        "locations": locations,
        "items": filtered,
        "all_items": all_items,
        "cards": cards,
        "summary": summary(all_items),
        "unlocated": unlocated,
        "recent": recent,
        "query": query,
        "area_id": area_id,
        "status": status,
    }


def issue_detail(item_id: str) -> dict[str, Any] | None:
    item = store.get_item(item_id)
    if item is None:
        return None
    return _decorate(item)


def area_detail(area_id: str) -> dict[str, Any] | None:
    location = store.get_location(area_id)
    if location is None:
        return None
    items = [_decorate(row) for row in store.list_items(area_id=area_id)]
    return {"location": location, "items": sort_items(items), "summary": summary(items)}


def all_items(*, query: str = "", area_id: str = "", status: str = "") -> list[dict[str, Any]]:
    return sort_items([_decorate(item) for item in store.list_items(area_id=area_id, status=status, query=query)])


def create_issue(fields: dict[str, Any], photo: dict[str, Any] | None = None) -> dict[str, Any]:
    return _decorate(store.create_item(fields, photo))


def submit_fix(
    item_id: str, photo: dict[str, Any], note: str, actor: str, expected_revision: int | None
) -> dict[str, Any]:
    return _decorate(store.record_fix(item_id, photo, note, actor, expected_revision))


def submit_inspection(
    item_id: str,
    *,
    result: str,
    note: str,
    evidence: dict[str, Any] | None,
    inspector: str,
    expected_revision: int | None,
) -> dict[str, Any]:
    return _decorate(store.record_inspection(item_id, result, note, evidence, inspector, expected_revision))


def assign_location(
    item_id: str, location_id: str, note: str, actor: str, expected_revision: int | None
) -> dict[str, Any]:
    return _decorate(store.assign_location(item_id, location_id, note, actor, expected_revision))


def export_rows(rows: Iterable[dict[str, Any]] | None = None) -> tuple[str, str]:
    items = list(rows if rows is not None else store.list_items())
    locations = store.list_locations()
    return unresolved_csv(items, locations), unresolved_markdown(
        items,
        locations,
        site=store.get_walk()["site"],
        generated_at=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
    )


def review_snapshot() -> dict[str, Any]:
    """复核用原始快照：问题、区域和巡检主记录由领域层重新计算。"""
    return {
        "walk": store.get_walk(),
        "items": store.list_items(),
        "locations": store.list_locations(),
    }


def demo_snapshot() -> dict[str, Any]:
    ensure_demo()
    return workbench()
