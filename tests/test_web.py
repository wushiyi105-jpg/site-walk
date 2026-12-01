import io

from PIL import Image

from site_walk.adapters.db import store


def jpeg_bytes(color="#8b8174"):
    image = Image.new("RGB", (1200, 900), color)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def test_public_and_workbench_pages(client):
    for path in ["/", "/app", "/app/items", "/app/areas/area-a", "/app/items/SW-001", "/app/report"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert "Site Walk" in response.text

    assert "云栖里商业街交付巡检" in client.get("/").text
    assert "位置待确认" in client.get("/app").text
    assert "未结问题单" in client.get("/app/report").text
    assert client.get("/app/areas/nope").status_code == 404
    assert client.get("/app/items/SW-999").status_code == 404


def test_auxiliary_pages_and_sample_media(client):
    for path in ["/app/assistant", "/app/settings", "/app/settings/ai", "/app/me", "/help", "/health"]:
        assert client.get(path).status_code == 200, path
    help_text = client.get("/help").text
    assert "小米" in help_text and "17612850106" in help_text
    assert "18384198104" not in help_text
    assert client.get("/media/sw-001-before.jpg").status_code == 200
    assert client.get("/media/sw-003-after-thumb.jpg").status_code == 200
    assert client.get("/media/../secret.jpg").status_code == 404


def test_invalid_new_item_stays_on_form_with_explanation(client):
    response = client.post(
        "/app/items/new",
        data={
            "title": "短",
            "description": "太短",
            "owner": "",
            "category": "finish",
            "severity": "low",
            "location_id": "area-a",
        },
    )
    assert response.status_code == 200
    assert "至少 4 个字" in response.text
    assert "保存现场问题" in response.text


def test_create_fix_inspect_flow_covers_upload_and_revision(client):
    created = client.post(
        "/app/items/new",
        files={"before_photo": ("before.jpg", jpeg_bytes(), "image/jpeg")},
        data={
            "title": "B 区后场新增裂缝",
            "description": "后场西侧墙面出现一条竖向裂缝，长度约 40cm。",
            "owner": "土建组",
            "category": "finish",
            "severity": "medium",
            "location_id": "area-c",
            "location_note": "B1 仓库西侧墙面",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    location = created.headers["location"]
    assert location.startswith("/app/items/SW-007")
    detail = client.get(location)
    assert detail.status_code == 200
    assert "修前" in detail.text
    item = store.get_item("SW-007")
    assert item["status"] == "open"
    assert item["before_photo"].endswith(".jpg")

    fixed = client.post(
        "/app/items/SW-007/fix",
        files={"after_photo": ("after.jpg", jpeg_bytes("#a99f91"), "image/jpeg")},
        data={"note": "裂缝已开槽修补并补漆。", "base_revision": str(item["revision"])},
        follow_redirects=False,
    )
    assert fixed.status_code == 303
    assert store.get_item("SW-007")["status"] == "fixed"

    inspected = client.post(
        "/app/items/SW-007/inspect",
        data={"result": "pass", "note": "现场复验通过，裂缝已封闭。", "base_revision": "2"},
        follow_redirects=False,
    )
    assert inspected.status_code == 303
    assert store.get_item("SW-007")["status"] == "closed"


def test_stale_revision_returns_409_and_preserves_previous_state(client):
    response = client.post(
        "/app/items/SW-001/fix",
        files={"after_photo": ("after.jpg", jpeg_bytes(), "image/jpeg")},
        data={"note": "尝试用旧页面覆盖。", "base_revision": "99"},
        follow_redirects=False,
    )
    assert response.status_code == 409
    assert "刷新后再提交" in response.text
    assert store.get_item("SW-001")["status"] == "open"


def test_unlocated_item_can_be_assigned_to_area(client):
    response = client.post(
        "/app/items/SW-006/location",
        data={"location_id": "area-c", "note": "B1 后场西侧门洞，确认柱号 C-12。", "base_revision": "1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    item = store.get_item("SW-006")
    assert item["location_id"] == "area-c"
    assert item["status"] == "open"


def test_export_csv_and_markdown_exclude_closed_but_item_csv_keeps_it(client):
    csv_text = client.get("/app/export/unresolved.csv").text
    assert "SW-001" in csv_text
    assert "SW-003" in csv_text
    assert "修补处比原墙深一度" in csv_text
    assert "SW-005" not in csv_text

    markdown = client.get("/app/export/unresolved.md").text
    assert "未结问题单" in markdown
    assert "SW-004" in markdown
    assert "SW-005" not in markdown

    closed_csv = client.get("/app/items/SW-005.csv").text
    assert "SW-005" in closed_csv
    assert "已闭环" in closed_csv


def test_legacy_routes_redirect_to_new_workbench(client):
    response = client.get("/app/records", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/app/items"
    response = client.get("/app/run", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/app/items/new"
