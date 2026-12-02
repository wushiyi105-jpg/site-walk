"""本地 OpenAI 兼容桩，只用于 site-walk v0.1.5 截图与分支证据，不是真实模型。

启动：python scripts/local_openai_stub.py --port 8765
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _plan(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    history = user.get("history") or []
    used = [item.get("tool") for item in history]
    last_result = (history[-1].get("result") if history else {}) or {}
    blocking = last_result.get("blocking_ids") or []
    if "issues" not in used:
        return {"action": "issues", "args": {}, "reason": "先看未结和阻断问题"}
    if blocking and "issue_context" not in used:
        return {
            "action": "issue_context",
            "args": {"issue": blocking[0]},
            "reason": "核对第一条阻断问题",
        }
    if "handover_basis" not in used:
        return {"action": "handover_basis", "args": {}, "reason": "确认交付规则和人工动作"}
    return {"action": "finish", "args": {}, "reason": "资料足够"}


def _judge(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    blocking = counts.get("blocking", 0)
    if blocking:
        rationale = (
            f"本机台账：{counts.get('total', 0)} 项已登记、{counts.get('unresolved', 0)} 项未结；"
            f"{blocking} 项阻断交付，不能直接交付。"
        )
        severity = "high"
        categories = ["交付阻断", "高风险未结", "复验退回", "位置待确认"]
        citations = [
            {"source": "summary"},
            {"source": "metric:未结"},
            {"source": "issue:SW-001.severity"},
            {"source": "tool:2"},
        ]
    else:
        rationale = (
            f"本机台账：{counts.get('total', 0)} 项已登记、{counts.get('unresolved', 0)} 项未结；"
            "没有阻断项，可按未结清单安排整改。"
        )
        severity = "medium"
        categories = ["带条件交付"]
        citations = [{"source": "summary"}, {"source": "tool:2"}]
    return {
        "severity": severity,
        "categories": categories,
        "rationale": rationale,
        "citations": citations,
        "uncertainties": ["现场修复质量、照片真伪和未登记问题未验证。"],
    }


def _explain(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    if counts.get("blocking"):
        summary = "本次巡检仍有阻断项，不能直接交付；先处理高风险、退回和待定位问题。"
        points = [
            f"{counts.get('blocking', 0)} 项阻断交付。",
            f"高风险未结 {counts.get('high_unresolved', 0)} 项、退回 {counts.get('rejected_unresolved', 0)} 项、"
            f"位置待确认 {counts.get('unlocated_unresolved', 0)} 项。",
            "先处理 SW-001、SW-003、SW-004、SW-006；处理后再回到同一条记录提交证据。",
            "待复验不等于闭环，不能把模型判断写成现场复验结论。",
        ]
    else:
        summary = "本次巡检没有阻断项，但仍需按未结清单安排整改。"
        points = ["未结问题已列入清单。", "交付时附未结问题单和责任人。"]
    return {
        "summary": summary,
        "points": points,
        "citations": [{"source": "summary"}, {"source": "issue:SW-001.severity"}],
        "uncertainty": "现场修复质量、照片真伪和隐蔽工程未验证。",
    }


def _memo(payload: dict[str, Any]) -> dict[str, Any]:
    user = json.loads(payload["messages"][-1]["content"])
    context = user.get("context") or {}
    counts = context.get("counts") or {}
    blocking = counts.get("blocking", 0)
    if blocking:
        body = (
            f"## 当前巡检\n{counts.get('total', 0)} 项已登记、{counts.get('unresolved', 0)} 项未结、"
            f"{counts.get('closed', 0)} 项闭环；{blocking} 项阻断交付。\n\n"
            "## 交付前必须处理\n先处理 SW-001（高风险未结）、SW-003（复验退回）、"
            "SW-004（高风险未结）和 SW-006（位置待确认）；处理后再回到同一条记录提交证据，"
            "不能直接交付。\n\n"
            "## 交接给下一班\n交接本页、未结问题 CSV/Markdown、区域清单和照片状态；"
            "任何状态改变仍需现场人员按原流程提交。\n\n"
            "## 边界\n本次只验证本机问题台账和巡检规则，没有验证现场修复质量、照片真伪、"
            "隐蔽工程或未登记问题。"
        )
        title = "云栖里商业街交付巡检复核单 · 阻断待处理"
    else:
        body = (
            f"## 当前巡检\n{counts.get('total', 0)} 项已登记、{counts.get('unresolved', 0)} 项未结、"
            f"{counts.get('closed', 0)} 项闭环；没有阻断项。\n\n"
            "## 交付前必须处理\n按未结问题单逐项安排整改，保留责任人和复验时间。\n\n"
            "## 交接给下一班\n交接本页、未结问题 CSV/Markdown 和照片状态。\n\n"
            "## 边界\n本次只验证本机问题台账和巡检规则。"
        )
        title = "云栖里商业街交付巡检复核单 · 带条件交付"
    return {"title": title, "body": body, "citations": [{"source": "summary"}]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        messages = payload.get("messages") or []
        system = messages[0].get("content", "") if messages else ""
        if "只读复核规划器" in system:
            content = _plan(payload)
        elif "复核判断器" in system:
            content = _judge(payload)
        elif "解释器" in system:
            content = _explain(payload)
        elif "交接单生成器" in system:
            content = _memo(payload)
        else:
            content = {"ok": True}
        body = json.dumps(
            {"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]},
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: Any) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
