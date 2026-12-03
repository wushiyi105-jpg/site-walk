import pytest

from site_walk.adapters.db import store
from site_walk.app.review import ReviewError, build_context, execute_tool, run_review
from site_walk.iface import web
from site_walk.iface.settings_store import SettingsStore


def _fp() -> str:
    from site_walk.iface import web

    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


class FakeReviewModel:
    def __init__(self, actions=None, judgment=None, memo=None):
        self.actions = list(actions or [])
        self.judgment = judgment or {
            "severity": "high",
            "categories": ["交付阻断"],
            "rationale": "当前仍有高风险未结，不能直接交付。",
            "citations": [{"source": "metric:未结", "label": "未结", "value": "5"}],
            "uncertainties": ["现场修复质量未验证。"],
        }
        self.memo = memo or {
            "title": "云栖里商业街交付巡检复核单",
            "body": (
                "## 当前巡检\n6 项已登记、5 项未结、1 项闭环。\n\n"
                "## 交付前必须处理\n先处理 SW-001。\n\n"
                "## 交接给下一班\n带走未结问题单。\n\n"
                "## 边界\n只依据本机台账。"
            ),
            "citations": [{"source": "summary", "label": "巡检摘要", "value": "5 项未结"}],
        }
        self.calls = []

    def propose_fields(self, text):
        return {"fields": {}}

    def plan_trace(self, context, history):
        self.calls.append(("plan", len(history)))
        if self.actions:
            return self.actions.pop(0)
        return {"action": "finish", "args": {}, "reason": "资料足够"}

    def judge_trace(self, context, history):
        self.calls.append(("judge", len(history)))
        return self.judgment

    def explain_trace(self, context, history, judgment):
        self.calls.append(("explain", len(history)))
        return {
            "summary": "本次巡检仍有阻断项。",
            "points": ["SW-001 是高等级未结。"],
            "citations": [{"source": "issue:SW-001.severity", "label": "等级", "value": "高"}],
            "uncertainty": "现场修复质量未验证。",
        }

    def generate_memo(self, context, history, judgment, explanation):
        self.calls.append(("generate", len(history)))
        return self.memo

    def test_connection(self):
        return None


def snapshot():
    return {
        "walk": store.get_walk(),
        "items": store.list_items(),
        "locations": store.list_locations(),
    }


def test_build_context_recomputes_counts_and_blocking(seeded):
    context = build_context(snapshot())
    assert context["counts"]["total"] == 6
    assert context["counts"]["unresolved"] == 5
    assert context["counts"]["closed"] == 1
    assert context["counts"]["unlocated_unresolved"] == 1
    assert context["counts"]["blocking"] == 4
    assert context["status"] == "blocked"
    assert context["counts"]["areas"] == 3
    assert [area["code"] for area in context["areas"]] == ["A", "B", "C"]


def test_run_review_forces_high_and_five_steps_when_blocked(seeded):
    model = FakeReviewModel(
        actions=[
            {"action": "issues", "args": {}, "reason": "先看未结"},
            {"action": "issue_context", "args": {"issue": "SW-001"}, "reason": "确认高风险项"},
            {"action": "handover_basis", "args": {}, "reason": "确认交付规则"},
            {"action": "finish", "args": {}, "reason": "资料足够"},
        ],
        judgment={
            "severity": "low",
            "categories": ["可以直接交付"],
            "rationale": "可以直接交付，现场看起来没问题。",
            "citations": [{"source": "issue:SW-001.severity", "label": "等级", "value": "高"}],
            "uncertainties": [],
        },
        memo={
            "title": "交接单",
            "body": (
                "## 当前巡检\n旧计数。\n\n"
                "## 交付前必须处理\n可以直接交付，没有问题。\n\n"
                "## 交接给下一班\n带走台账。\n\n"
                "## 边界\n只依据台账。"
            ),
            "citations": [{"source": "summary", "label": "巡检摘要", "value": "5 项未结"}],
        },
    )
    review = run_review(snapshot(), model, "fake-model")
    assert review["judgment"]["severity"] == "high"
    assert review["severity_label"] == "不能直接交付"
    assert "不能直接交付" in review["judgment"]["rationale"]
    assert "可以直接交付" not in review["judgment"]["rationale"]
    assert len(review["tool_trace"]) == 5
    assert [step["tool"] for step in review["tool_trace"]] == [
        "walk_context",
        "issues",
        "issue_context",
        "handover_basis",
        "finish",
    ]
    assert "4 项阻断交付" in review["memo"]["body"]
    assert "可以直接交付" not in review["memo"]["body"]
    assert "SW-001" in review["memo"]["body"]


def test_run_review_clean_snapshot_uses_two_steps_and_none(seeded):
    base = snapshot()
    clean_items = [dict(item, status="closed", revision=item["revision"] + 1) for item in base["items"]]
    clean = {"walk": base["walk"], "items": clean_items, "locations": base["locations"]}
    model = FakeReviewModel(
        actions=[{"action": "finish", "args": {}, "reason": "已全部闭环"}],
        judgment={
            "severity": "none",
            "categories": [],
            "rationale": "全部闭环。",
            "citations": [],
            "uncertainties": [],
        },
        memo={
            "title": "已清巡检交接单",
            "body": (
                "## 当前巡检\n全部闭环。\n\n## 交付前必须处理\n无。\n\n## 交接给下一班\n归档。\n\n## 边界\n只依据台账。"
            ),
            "citations": [],
        },
    )
    review = run_review(clean, model, "fake-model")
    assert review["status"] == "clean"
    assert review["judgment"]["severity"] == "none"
    assert len(review["tool_trace"]) == 2
    assert [step["tool"] for step in review["tool_trace"]] == ["walk_context", "finish"]


def test_tool_whitelist_rejects_unknown_issue_and_extra_args(seeded):
    context = build_context(snapshot())
    with pytest.raises(ReviewError, match="不能读取任意记录"):
        execute_tool("issue_context", {"issue": "SW-999"}, context)
    with pytest.raises(ReviewError, match="不接受参数"):
        execute_tool("walk_context", {"sql": "select 1"}, context)
    row = execute_tool("issue_context", {"issue": "SW-001"}, context)
    assert row["id"] == "SW-001"
    assert row["severity"] == "high"


@pytest.fixture()
def review_settings(tmp_path, monkeypatch):
    store_obj = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(web, "settings_store", store_obj)
    return store_obj


def test_review_web_consent_requires_configured_model_and_confirmation(client, review_settings, monkeypatch):
    consent = client.get("/app/review")
    assert consent.status_code == 200
    assert "先确认" in consent.text
    assert "模型还没接通" in consent.text

    called = []
    monkeypatch.setattr(web, "build_model_client", lambda config: called.append(config))
    response = client.post("/app/review", data={"confirm_send": "yes", "config_fingerprint": _fp()})
    assert response.status_code == 422
    assert "尚未保存完整" in response.text
    assert called == []

    review_settings.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    no_confirm = client.post("/app/review", data={})
    assert no_confirm.status_code == 400
    assert "没有确认发送范围" in no_confirm.text
    assert called == []


def test_review_web_flow_saves_memo_and_returns_409_for_stale_page(client, review_settings, monkeypatch):
    review_settings.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    model = FakeReviewModel(
        actions=[
            {"action": "issues", "args": {}, "reason": "先看未结"},
            {"action": "issue_context", "args": {"issue": "SW-001"}, "reason": "确认高风险项"},
            {"action": "handover_basis", "args": {}, "reason": "确认规则"},
            {"action": "finish", "args": {}, "reason": "资料足够"},
        ]
    )
    monkeypatch.setattr(web, "build_model_client", lambda config: model)
    response = client.post(
        "/app/review", data={"confirm_send": "yes", "config_fingerprint": _fp()}, follow_redirects=False
    )
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/app/reviews/walk-review-")
    detail = client.get(location)
    assert detail.status_code == 200
    assert "巡检复核" in detail.text
    assert "不能直接交付" in detail.text
    assert "5 步" in detail.text
    assert "巡检交接单" in detail.text
    export = client.get(location.split("?")[0] + "/export.md")
    assert export.status_code == 200
    assert "## 工具轨迹" in export.text
    assert "SW-001" in export.text

    review_id = location.split("/app/reviews/")[1].split("?")[0]
    saved = client.post(
        f"/app/reviews/{review_id}/memo",
        data={
            "expected_revision": "1",
            "memo_title": "已编辑交接单",
            "memo_body": (
                "## 当前巡检\n已编辑。\n\n## 交付前必须处理\n处理 SW-001。\n\n"
                "## 交接给下一班\n带走未结单。\n\n## 边界\n只依据台账。"
            ),
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    assert saved.headers["location"].endswith("?saved=1")

    stale = client.post(
        f"/app/reviews/{review_id}/memo",
        data={
            "expected_revision": "1",
            "memo_title": "旧页面内容",
            "memo_body": "## 当前巡检\n旧页面。\n\n## 交付前必须处理\n旧。\n\n## 交接给下一班\n旧。\n\n## 边界\n旧。",
        },
    )
    assert stale.status_code == 409
    assert "这个页面已过期" in stale.text
    assert "旧页面内容" in stale.text
    assert "当前版本：2" in stale.text


class FeedbackModel(FakeReviewModel):
    """同一次巡检里按上一步工具的真实返回值改选动作。"""

    def __init__(self) -> None:
        super().__init__(actions=[])

    def plan_trace(self, context, history):
        self.calls.append(("plan", len(history)))
        last = history[-1]
        if last["tool"] == "walk_context":
            return {"action": "issues", "args": {}, "reason": "先读未结清单"}
        if last["tool"] == "issues":
            if last.get("error"):
                return {"action": "finish", "args": {}, "reason": "未结清单读取失败，停止并请人工确认"}
            blocking = last.get("result", {}).get("blocking_ids") or []
            if blocking:
                return {"action": "issue_context", "args": {"issue": blocking[0]}, "reason": "读到阻断项，核对第一条"}
            return {"action": "handover_basis", "args": {}, "reason": "工具返回无阻断，改看交接规则"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}


def test_same_planner_branches_on_controlled_tool_result(seeded, monkeypatch):
    import site_walk.app.review as review_mod

    data = snapshot()
    real = review_mod.execute_tool
    mode = {"value": "dirty"}

    def controlled(name, args, context):
        if name == "issues":
            if mode["value"] == "error":
                raise review_mod.ReviewError("未结清单暂时不可读")
            if mode["value"] == "clean":
                return {
                    "issues": [],
                    "count": 0,
                    "blocking_count": 0,
                    "blocking_ids": [],
                    "rejected_ids": [],
                    "fixed_ids": [],
                    "unlocated_ids": [],
                    "summary": "没有未结项。",
                    "limits": "",
                }
        return real(name, args, context)

    monkeypatch.setattr(review_mod, "execute_tool", controlled)
    model = FeedbackModel()

    dirty = run_review(data, model, "fake-model")
    assert dirty["tool_trace"][1]["tool"] == "issues"
    assert dirty["tool_trace"][2]["tool"] == "issue_context"
    assert dirty["tool_trace"][2]["args"]["issue"] == dirty["tool_trace"][1]["result"]["blocking_ids"][0]

    mode["value"] = "clean"
    clean = run_review(data, model, "fake-model")
    assert clean["tool_trace"][1]["result"]["blocking_ids"] == []
    assert clean["tool_trace"][2]["tool"] == "handover_basis"

    mode["value"] = "error"
    failed = run_review(data, model, "fake-model")
    assert "不可读" in failed["tool_trace"][1]["error"]
    assert failed["tool_trace"][2]["tool"] == "finish"
    assert "读取失败" in failed["tool_trace"][2]["summary"]
