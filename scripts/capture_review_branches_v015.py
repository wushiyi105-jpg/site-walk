"""生成 Site Walk v0.1.5 两条工具分支证据：有阻断项 / 全部闭环。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

DB_FILE = Path(tempfile.mkdtemp()) / "site-walk-branches.db"
os.environ["SITE_WALK_DB"] = str(DB_FILE)

from site_walk.adapters import db as db_module  # noqa: E402
from site_walk.adapters.db import store  # noqa: E402
from site_walk.app.review import run_review  # noqa: E402


class BranchModel:
    def __init__(self, plans, judgment, explanation, memo):
        self.plans = list(plans)
        self.judgment = judgment
        self.explanation = explanation
        self.memo = memo

    def plan_trace(self, context, history):
        return self.plans.pop(0) if self.plans else {"action": "finish", "args": {}, "reason": "资料足够"}

    def judge_trace(self, context, history):
        return dict(self.judgment)

    def explain_trace(self, context, history, judgment):
        return dict(self.explanation)

    def generate_memo(self, context, history, judgment, explanation):
        return dict(self.memo)


def _snapshot():
    return {
        "walk": store.get_walk(),
        "items": store.list_items(),
        "locations": store.list_locations(),
    }


def _problem():
    plans = [
        {"action": "issues", "args": {}, "reason": "先看未结和阻断问题"},
        {"action": "issue_context", "args": {"issue": "SW-001"}, "reason": "核对第一条阻断问题"},
        {"action": "handover_basis", "args": {}, "reason": "确认交付规则"},
        {"action": "finish", "args": {}, "reason": "资料足够"},
    ]
    judgment = {
        "severity": "low",
        "categories": ["交付阻断", "高风险未结"],
        "rationale": "本机台账显示仍有高风险未结，不能直接交付。",
        "citations": [{"source": "summary"}, {"source": "issue:SW-001.severity"}, {"source": "tool:2"}],
        "uncertainties": ["现场修复质量未验证。"],
    }
    explanation = {
        "summary": "本次巡检有 4 项阻断交付，先处理高风险、退回和待定位问题。",
        "points": ["SW-001 是高等级未结。", "SW-003 是复验退回。", "SW-006 位置待确认。"],
        "citations": [{"source": "summary"}],
        "uncertainty": "照片真伪未验证。",
    }
    memo = {
        "title": "云栖里商业街交付巡检复核单 · 阻断待处理",
        "body": (
            "## 当前巡检\n6 项已登记。\n\n"
            "## 交付前必须处理\n可以直接交付。\n\n"
            "## 交接给下一班\n带走未结单。\n\n"
            "## 边界\n只依据台账。"
        ),
        "citations": [{"source": "summary"}],
    }
    return run_review(_snapshot(), BranchModel(plans, judgment, explanation, memo), "branch-stub")


def _clean():
    snapshot = _snapshot()
    items = [dict(item, status="closed", revision=item["revision"] + 1) for item in snapshot["items"]]
    clean = {"walk": snapshot["walk"], "items": items, "locations": snapshot["locations"]}
    judgment = {
        "severity": "none",
        "categories": ["全部闭环"],
        "rationale": "全部问题已闭环，本次巡检已清。",
        "citations": [{"source": "summary"}],
        "uncertainties": ["现场修复质量未验证。"],
    }
    explanation = {
        "summary": "本次巡检没有未结问题。",
        "points": ["6 项均已闭环。"],
        "citations": [{"source": "summary"}],
        "uncertainty": "现场修复质量未验证。",
    }
    memo = {
        "title": "云栖里商业街交付巡检复核单 · 已清",
        "body": (
            "## 当前巡检\n6 项已全部闭环。\n\n"
            "## 交付前必须处理\n无。\n\n"
            "## 交接给下一班\n归档本次巡检。\n\n"
            "## 边界\n只依据台账。"
        ),
        "citations": [{"source": "summary"}],
    }
    plans = [{"action": "finish", "args": {}, "reason": "全部闭环"}]
    return run_review(clean, BranchModel(plans, judgment, explanation, memo), "branch-stub")


def _section_flags(review):
    return {
        heading: f"## {heading}" in review["memo"]["body"]
        for heading in ["当前巡检", "交付前必须处理", "交接给下一班", "边界"]
    }


def main() -> None:
    db_module.init_db()
    store.ensure_seed()
    problem = _problem()
    clean = _clean()
    payload = {
        "version": "0.1.5",
        "branches": {
            "blocked-walk": {
                "status": problem["status"],
                "severity": problem["judgment"]["severity"],
                "steps": [step["tool"] for step in problem["tool_trace"]],
                "stop_reason": problem["stop_reason"],
                "memo_sections": _section_flags(problem),
                "memo_has_action": "先处理" in problem["memo"]["body"],
                "memo_has_unsafe": "可直接交付" in problem["memo"]["body"],
                "checks": {
                    "five_steps": len(problem["tool_trace"]) == 5,
                    "forced_high": problem["judgment"]["severity"] == "high",
                    "has_four_sections": all(_section_flags(problem).values()),
                },
            },
            "clean-walk": {
                "status": clean["status"],
                "severity": clean["judgment"]["severity"],
                "steps": [step["tool"] for step in clean["tool_trace"]],
                "stop_reason": clean["stop_reason"],
                "memo_sections": _section_flags(clean),
                "memo_has_action": "按未结清单" in clean["memo"]["body"],
                "checks": {
                    "two_steps": len(clean["tool_trace"]) == 2,
                    "severity_none": clean["judgment"]["severity"] == "none",
                    "has_four_sections": all(_section_flags(clean).values()),
                },
            },
        },
    }
    out = Path("assets/evidence/site-walk-v0.1.5-review-branches.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
