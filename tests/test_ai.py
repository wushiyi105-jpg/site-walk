import re

import pytest
from fastapi.testclient import TestClient

from site_walk.app.assistant import generate_draft
from site_walk.iface import web
from site_walk.iface.settings_store import SettingsStore
from site_walk.ports.model_client import ModelError


class FakeModel:
    def __init__(self, fields):
        self.fields = fields

    def propose_fields(self, text: str):
        assert text.strip()
        return {"fields": {k: str(v) for k, v in self.fields.items()}}

    def test_connection(self):
        return None


class FailingModel:
    def propose_fields(self, text: str):
        raise ModelError("timeout", "模型请求超过 20 秒")

    def test_connection(self):
        raise ModelError("http", "Key 无效或没有权限")


def test_generate_draft_marks_all_fields_for_review_and_filters_unknown_category():
    client = FakeModel(
        {
            "title": "后场踢脚线脱落",
            "description": "后场西侧门洞一段踢脚线整段翘起，长度约 2m。",
            "location_hint": "后场西侧门洞，靠近消防栓箱",
            "category": "decorate",
            "severity": "high",
            "owner": "项目经理",
        }
    )
    draft = generate_draft("后场西侧门洞踢脚线翘起，项目经理说先记下来。", client, "fake-model")
    assert draft["ready"] is True
    assert draft["needs_review"] is True
    assert draft["fields"]["title"] == "后场踢脚线脱落"
    assert "category" not in draft["fields"]
    assert any("不在可选分类" in item for item in draft["missing"])
    assert all(item["status"] == "待确认" for item in draft["field_proposals"])


def test_generate_draft_rejects_empty_text_and_empty_model_output():
    with pytest.raises(ModelError, match="粘贴"):
        generate_draft(" ", FakeModel({}), "fake")
    draft = generate_draft("现场有一段文字", FakeModel({}), "fake")
    assert draft["ready"] is False
    assert draft["missing"]


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(web, "settings_store", store)
    return store


def test_settings_save_encrypts_key_without_calling_model(settings, monkeypatch):
    def should_not_call(config):
        raise AssertionError("保存配置不应请求模型")

    monkeypatch.setattr(web, "build_model_client", should_not_call)
    client = TestClient(web.app)
    response = client.post(
        "/app/settings/ai",
        follow_redirects=False,
        data={"base_url": "https://example.com/v1", "model": "fake-model", "api_key": "sk-test-1234"},
    )
    assert response.status_code == 303
    raw = settings.settings_path.read_text("utf-8")
    assert "sk-test-1234" not in raw
    assert settings.ai_view()["key_mask"].endswith("1234")
    assert "••••1234" in client.get("/app/settings/ai").text


def test_model_failure_keeps_text_and_writes_no_draft(settings, monkeypatch):
    settings.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "build_model_client", lambda config: FailingModel())
    client = TestClient(web.app)
    text = "这是一段不能丢的原文"
    response = client.post("/app/assistant", data={"text": text})
    assert response.status_code == 200
    assert text in response.text
    assert "模型请求超过 20 秒" in response.text
    assert "回填到登记表单" not in response.text


def test_unconfigured_assistant_does_not_use_local_rules(settings):
    client = TestClient(web.app)
    text = "没有模型也不能假装成功"
    response = client.post("/app/assistant", data={"text": text})
    assert response.status_code == 200
    assert "尚未保存完整的 Base URL" in response.text
    assert text in response.text


def test_draft_applies_to_new_item_form(settings, monkeypatch):
    settings.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(
        web,
        "build_model_client",
        lambda config: FakeModel(
            {
                "title": "后场踢脚线脱落",
                "description": "后场西侧门洞一段踢脚线翘起。",
                "location_hint": "后场西侧门洞，靠近消防栓箱",
                "category": "finish",
                "severity": "low",
                "owner": "项目经理",
            }
        ),
    )
    client = TestClient(web.app)
    response = client.post("/app/assistant", data={"text": "样例原文"})
    assert response.status_code == 200
    assert "待确认" in response.text
    match = re.search(r"/app/items/new\?draft=([0-9a-f]+)", response.text)
    assert match, response.text
    filled = client.get(f"/app/items/new?draft={match.group(1)}")
    assert filled.status_code == 200
    assert "后场踢脚线脱落" in filled.text
    assert "项目经理" in filled.text
