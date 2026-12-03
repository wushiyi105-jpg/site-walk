"""AI 巡检复核：判断本次巡检能不能交付、解释阻断项、生成交接单，并做有限只读规划。

模型只读取本机根据问题台账重算出的区域和问题摘要；不读取照片原图、不自动改状态、
不替人复验，也不把“模型说通过”写成业务结论。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

from site_walk.domain.walk import (
    area_stats,
    category_label,
    is_unresolved,
    severity_label,
    sort_items,
    status_label,
    summary,
)
from site_walk.ports.model_client import ModelClient, ModelError

MAX_STEPS = 5
MAX_TEXT = 6000
LIMITS = "只依据本机问题台账和巡检规则；不验证现场实际修复质量、照片真伪、责任人口头承诺、隐蔽工程或未登记的问题。"
ALLOWED_TOOLS = {
    "walk_context": "读取本次巡检的汇总、各区域计数、未结和阻断问题编号；无参数。",
    "issues": "读取全部未结问题，按退回、待修、待复验排序；无参数。",
    "issue_context": "读取一条本次巡检里的问题；参数只能是本次台账中的 issue。",
    "handover_basis": "读取交付规则、阻断项和下一步人工动作；无参数。",
    "finish": "资料足够时结束规划；无参数。",
}
ISSUE_FIELDS = {
    "id",
    "title",
    "area",
    "area_code",
    "floor",
    "severity",
    "severity_label",
    "category",
    "category_label",
    "status",
    "status_label",
    "owner",
    "location",
    "unlocated",
    "has_before",
    "has_after",
    "last_result",
    "last_action",
    "open_hours",
}
AREA_FIELDS = {
    "code",
    "name",
    "floor",
    "total",
    "unresolved",
    "blocking",
    "open",
    "fixed",
    "rejected",
    "closed",
    "unlocated",
}
ISSUE_FIELD_LABELS = {
    "id": "编号",
    "title": "标题",
    "area": "区域",
    "area_code": "区域代码",
    "floor": "楼层",
    "severity": "等级",
    "severity_label": "等级文字",
    "category": "分类",
    "category_label": "分类文字",
    "status": "状态",
    "status_label": "状态文字",
    "owner": "责任人",
    "location": "位置线索",
    "unlocated": "位置待确认",
    "has_before": "有修前照片",
    "has_after": "有修后照片",
    "last_result": "最近复验",
    "last_action": "最近动作",
    "open_hours": "已登记小时",
}
AREA_FIELD_LABELS = {
    "code": "区域代码",
    "name": "区域名",
    "floor": "楼层",
    "total": "总数",
    "unresolved": "未结",
    "blocking": "阻断",
    "open": "待修",
    "fixed": "待复验",
    "rejected": "退回",
    "closed": "闭环",
    "unlocated": "待定位",
}


class ReviewError(ValueError):
    """用户可读的复核失败；页面保留现场并给重试入口。"""


class Citation(BaseModel):
    source: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=240)


class Judgment(BaseModel):
    severity: Literal["none", "low", "medium", "high"]
    categories: list[str] = Field(default_factory=list, max_length=8)
    rationale: str = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainties: list[str] = Field(default_factory=list, max_length=8)


class Explanation(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    points: list[str] = Field(default_factory=list, max_length=8)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainty: str = Field(default="", max_length=600)


class Memo(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    citations: list[Citation] = Field(default_factory=list, max_length=12)


class PlanDecision(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=600)


def _text(value: Any, limit: int = 240) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _num(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.now().astimezone().tzinfo)
    try:
        parsed = datetime.fromisoformat(str(value))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return parsed
    except (TypeError, ValueError):
        return None


def _open_hours(value: Any) -> int:
    created = _parse_time(value)
    if created is None:
        return 0
    delta = (datetime.now().astimezone() - created.astimezone()).total_seconds() / 3600
    return max(0, int(delta))


def _public_context(context: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in context.items() if not key.startswith("_")}


def _issue_rows(items: list[dict[str, Any]], locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    areas = {str(row["id"]): row for row in locations}
    rows: list[dict[str, Any]] = []
    for item in sort_items(items):
        area = areas.get(str(item.get("location_id") or ""), {})
        events = item.get("events") or []
        last_inspection = next((event for event in events if event.get("kind") == "inspect"), None)
        rows.append(
            {
                "id": _text(item.get("id"), 24),
                "title": _text(item.get("title"), 120),
                "area": f"{area.get('code', '')} 区 · {area.get('name', '')}".strip(" ·") if area else "位置待确认",
                "area_code": _text(area.get("code"), 8),
                "floor": _text(area.get("floor"), 20),
                "severity": _text(item.get("severity"), 12),
                "severity_label": severity_label(str(item.get("severity") or "")),
                "category": _text(item.get("category"), 20),
                "category_label": category_label(str(item.get("category") or "")),
                "status": _text(item.get("status"), 16),
                "status_label": status_label(str(item.get("status") or "")),
                "owner": _text(item.get("owner"), 60),
                "location": _text(item.get("location_note"), 200) or "未填写具体位置",
                "unlocated": not bool(item.get("location_id")),
                "has_before": bool(item.get("before_photo")),
                "has_after": bool(item.get("after_photo")),
                "last_result": _text((last_inspection or {}).get("result"), 12),
                "last_action": _text((last_inspection or {}).get("note"), 120),
                "open_hours": _open_hours(item.get("created_at")),
            }
        )
    return rows


def _is_blocking(issue: dict[str, Any]) -> bool:
    return bool(
        is_unresolved(issue)
        and (issue.get("severity") == "high" or issue.get("status") == "rejected" or issue.get("unlocated"))
    )


def _area_rows(items: list[dict[str, Any]], locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards = area_stats(items, locations)
    rows: list[dict[str, Any]] = []
    for card in cards:
        scoped = [item for item in items if str(item.get("location_id") or "") == str(card["id"])]
        issues = _issue_rows(scoped, locations)
        counts = card["counts"]
        rows.append(
            {
                "code": _text(card.get("code"), 8),
                "name": _text(card.get("name"), 80),
                "floor": _text(card.get("floor"), 20),
                "total": int(counts["total"]),
                "unresolved": int(counts["unresolved"]),
                "blocking": sum(1 for issue in issues if _is_blocking(issue)),
                "open": int(counts["open"]),
                "fixed": int(counts["fixed"]),
                "rejected": int(counts["rejected"]),
                "closed": int(counts["closed"]),
                "unlocated": int(counts["unlocated"]),
            }
        )
    return rows


def build_context(snapshot: dict[str, Any]) -> dict[str, Any]:
    """从问题台账重算巡检摘要，不信任工作台缓存里的旧计数。"""
    walk = snapshot.get("walk")
    items = snapshot.get("items")
    locations = snapshot.get("locations")
    if not isinstance(walk, dict) or not isinstance(items, list) or not isinstance(locations, list):
        raise ReviewError("本次巡检缺少问题或区域数据，先刷新工作台再复核。")
    try:
        counts = summary(items)
        issues = _issue_rows(items, locations)
        areas = _area_rows(items, locations)
    except (KeyError, TypeError, ValueError) as exc:
        raise ReviewError(f"巡检数据不完整，先刷新工作台：{exc}") from exc
    blocking = [issue for issue in issues if _is_blocking(issue)]
    unresolved = [issue for issue in issues if is_unresolved(issue)]
    fixed = [issue for issue in issues if issue["status"] == "fixed"]
    rejected = [issue for issue in issues if issue["status"] == "rejected"]
    unlocated = [issue for issue in unresolved if issue["unlocated"]]
    high = [issue for issue in unresolved if issue["severity"] == "high"]
    counts.update(
        {
            "blocking": len(blocking),
            "areas": len(areas),
            "high_unresolved": len(high),
            "fixed_unresolved": len(fixed),
            "rejected_unresolved": len(rejected),
            "unlocated_unresolved": len(unlocated),
        }
    )
    status = "blocked" if blocking else ("conditional" if unresolved else "clean")
    status_label_ = {
        "blocked": "不能直接交付",
        "conditional": "带条件交付",
        "clean": "本次巡检已清",
    }[status]
    summary_text = f"{counts['total']} 项已登记 · {counts['unresolved']} 项未结 · {counts['closed']} 项闭环" + (
        f"；{len(blocking)} 项阻断交付" if blocking else ""
    )
    metrics = [
        {
            "label": "未结",
            "value": str(counts["unresolved"]),
            "tone": "bad" if counts["unresolved"] else "good",
        },
        {
            "label": "高风险",
            "value": str(counts["high_unresolved"]),
            "tone": "bad" if counts["high_unresolved"] else "good",
        },
        {
            "label": "复验退回",
            "value": str(counts["rejected_unresolved"]),
            "tone": "bad" if counts["rejected_unresolved"] else "good",
        },
        {
            "label": "位置待确认",
            "value": str(counts["unlocated_unresolved"]),
            "tone": "bad" if counts["unlocated_unresolved"] else "good",
        },
    ]
    return {
        "walk_id": _text(walk.get("id"), 24),
        "title": _text(walk.get("name", "现场巡检"), 160),
        "site": _text(walk.get("site"), 160),
        "scheduled_on": _text(walk.get("scheduled_on"), 10),
        "status": status,
        "status_label": status_label_,
        "summary": summary_text,
        "counts": counts,
        "metrics": metrics,
        "areas": areas,
        "issues": issues,
        "source": {
            "walk_id": _text(walk.get("id"), 24),
            "scheduled_on": _text(walk.get("scheduled_on"), 10),
            "created_at": _text(walk.get("created_at"), 40),
        },
        "allowed_tools": ALLOWED_TOOLS,
        "limits": LIMITS,
        "_issues": issues,
        "_areas": areas,
    }


def _tool_walk_context(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    unresolved = [issue for issue in context["_issues"] if is_unresolved(issue)]
    blocking = [issue for issue in context["_issues"] if _is_blocking(issue)]
    return {
        "title": context["title"],
        "site": context["site"],
        "scheduled_on": context["scheduled_on"],
        "summary": context["summary"],
        "status": context["status"],
        "status_label": context["status_label"],
        "metrics": context["metrics"],
        "counts": counts,
        "area_codes": [area["code"] for area in context["_areas"]],
        "unresolved_ids": [issue["id"] for issue in unresolved],
        "blocking_ids": [issue["id"] for issue in blocking],
        "quick_summary": (
            f"{counts['total']} 项已登记，{counts['unresolved']} 项未结，"
            f"{counts['closed']} 项闭环；{counts['blocking']} 项阻断交付，"
            f"高风险未结 {counts['high_unresolved']} 项。"
        ),
    }


def _tool_issues(context: dict[str, Any]) -> dict[str, Any]:
    rows = [issue for issue in context["_issues"] if is_unresolved(issue)]
    blocking = [issue for issue in rows if _is_blocking(issue)]
    return {
        "issues": rows,
        "count": len(rows),
        "blocking_count": len(blocking),
        "blocking_ids": [issue["id"] for issue in blocking],
        "rejected_ids": [issue["id"] for issue in rows if issue["status"] == "rejected"],
        "fixed_ids": [issue["id"] for issue in rows if issue["status"] == "fixed"],
        "unlocated_ids": [issue["id"] for issue in rows if issue["unlocated"]],
        "summary": (
            f"{len(rows)} 项未结，{len(blocking)} 项阻断交付；"
            + ("先看 " + "、".join(issue["id"] for issue in blocking[:4]) if blocking else "其余按未结清单排期。")
        ),
        "limits": LIMITS,
    }


def _tool_issue_context(context: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    if set(args) - {"issue"}:
        raise ReviewError("issue_context 只接受 issue 参数")
    issue_id = _text(args.get("issue"), 30).strip().upper()
    if not issue_id:
        raise ReviewError("issue_context 需要本次台账里的 issue")
    row = next((issue for issue in context["_issues"] if issue["id"] == issue_id), None)
    if row is None:
        raise ReviewError("问题不在本次巡检台账中，不能读取任意记录")
    return {
        **row,
        "summary": (
            f"{issue_id}：{row['title']}；{row['area']}，{row['severity_label']}，{row['status_label']}"
            + ("；位置待确认" if row["unlocated"] else "")
            + ("；已有修后照片" if row["has_after"] else "；尚无修后照片")
        ),
        "meaning": "问题状态、区域、等级、责任人和照片有无来自本机台账，不是模型改状态。",
    }


def _tool_handover_basis(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    blocking = [issue for issue in context["_issues"] if _is_blocking(issue)]
    unresolved = [issue for issue in context["_issues"] if is_unresolved(issue)]
    actions: list[str] = []
    for issue in blocking[:4]:
        reason = (
            "高风险未结"
            if issue["severity"] == "high"
            else "复验退回"
            if issue["status"] == "rejected"
            else "位置待确认"
        )
        actions.append(f"先处理 {issue['id']}（{reason}）：{issue['title']}；处理后再回到同一条记录复验。")
    if counts["fixed_unresolved"]:
        actions.append(f"有 {counts['fixed_unresolved']} 项待复验，先安排现场复验，不能直接当闭环。")
    if unresolved and not blocking:
        actions.append("按未结清单逐项整改，交付时附未结问题单和责任人。")
    if not actions:
        actions.append("全部问题已闭环，可归档本次巡检并保留导出文件。")
    return {
        "counts": counts,
        "rules": (
            "高风险未结、复验退回或位置待确认的问题阻断交付；待复验不等于闭环；"
            "模型只做复核建议，状态改变必须由现场人员按原流程提交证据。"
        ),
        "can_deliver": not blocking,
        "blocking_issues": blocking,
        "actions": actions,
        "limits": LIMITS,
        "summary": (
            f"{len(blocking)} 项阻断交付，不能直接归档。" if blocking else "没有阻断项，按未结清单决定是否带条件交付。"
        ),
    }


def execute_tool(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    if name not in ALLOWED_TOOLS:
        raise ReviewError(f"未登记的工具：{name}")
    if not isinstance(args, dict):
        raise ReviewError("工具参数必须是对象")
    if name == "finish":
        return {"summary": "规划结束", "finished": True}
    if name not in {"issue_context"} and args:
        raise ReviewError(f"{name} 不接受参数")
    if name == "walk_context":
        return _tool_walk_context(context)
    if name == "issues":
        return _tool_issues(context)
    if name == "issue_context":
        return _tool_issue_context(context, args)
    if name == "handover_basis":
        return _tool_handover_basis(context)
    raise ReviewError(f"未登记的工具：{name}")


def _as_text(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, list):
        return "、".join(str(item) for item in value) if value else "无"
    return str(value)


def _resolve_source(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    source: str,
) -> tuple[str, str] | None:
    source = source.strip()
    if source == "summary":
        return "巡检摘要", context["summary"]
    if source.startswith("metric:"):
        label = source.split(":", 1)[1]
        metric = next((item for item in context["metrics"] if item["label"] == label), None)
        if metric is None:
            return None
        return f"指标 · {label}", metric["value"]
    if source.startswith("issue:"):
        rest = source.split(":", 1)[1]
        issue_id, _, field = rest.partition(".")
        row = next((item for item in context["_issues"] if item["id"] == issue_id), None)
        if row is None:
            return None
        if not field:
            field = "status"
        if field not in ISSUE_FIELDS:
            return None
        return (
            f"问题 · {issue_id} · {ISSUE_FIELD_LABELS.get(field, field)}",
            _as_text(row.get(field, "")),
        )
    if source.startswith("area:"):
        rest = source.split(":", 1)[1]
        area_code, _, field = rest.partition(".")
        row = next((item for item in context["_areas"] if item["code"] == area_code.upper()), None)
        if row is None:
            return None
        if not field:
            field = "unresolved"
        if field not in AREA_FIELDS:
            return None
        return (
            f"区域 · {area_code} · {AREA_FIELD_LABELS.get(field, field)}",
            _as_text(row.get(field, "")),
        )
    if source.startswith("tool:"):
        try:
            step_no = int(source.split(":", 1)[1])
        except ValueError:
            return None
        step = next((item for item in history if int(item.get("step", 0)) == step_no), None)
        if step is None or step.get("error"):
            return None
        return f"工具 {step['tool']} 第 {step_no} 步", str(step.get("summary") or "")[:200]
    return None


def _normalize_citations(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    raw: list[Citation],
) -> tuple[list[dict[str, str]], list[str]]:
    citations: list[dict[str, str]] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for citation in raw:
        source = citation.source.strip()
        if not source or source in seen:
            continue
        resolved = _resolve_source(context, history, source)
        if resolved is None:
            dropped.append(source)
            continue
        label, value = resolved
        citations.append({"source": source, "label": label, "value": value})
        seen.add(source)
    return citations, dropped


SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _floor(context: dict[str, Any]) -> str:
    counts = context["counts"]
    if counts["blocking"]:
        return "high"
    unresolved = [issue for issue in context["_issues"] if is_unresolved(issue)]
    if not unresolved:
        return "none"
    if all(issue["severity"] == "low" for issue in unresolved):
        return "low"
    return "medium"


def _guard_delivery_text(text: str, blocking: bool) -> str:
    if not blocking:
        return text
    text = re.sub(r"(?<!不)可以直接交付", "不能直接交付", text)
    text = re.sub(r"(?<!不)可直接交付", "不能直接交付", text)
    text = re.sub(r"(?<!不)可以交付", "不能直接交付", text)
    text = re.sub(r"(?<!不)可交付", "不能直接交付", text)
    return text


def _parse_judgment(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        judgment = Judgment.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型判断字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, judgment.citations)
    floor = _floor(context)
    severity: str = judgment.severity
    if floor == "none":
        severity = "none"
    elif SEVERITY_RANK[severity] < SEVERITY_RANK[floor]:
        severity = floor
    counts = context["counts"]
    blocking = bool(counts["blocking"])
    uncertainties = [str(item)[:400] for item in judgment.uncertainties] + [f"来源未定位：{item}" for item in dropped]
    if blocking:
        note = f"当前有 {counts['blocking']} 项阻断交付，不能写成可直接交付或已通过。"
        if not any("阻断" in item or "不能直接" in item for item in uncertainties):
            uncertainties.append(note)
    if not any("现场" in item or "照片" in item for item in uncertainties):
        uncertainties.append(LIMITS)
    return {
        "severity": severity,
        "categories": [str(item)[:60] for item in judgment.categories],
        "rationale": _guard_delivery_text(judgment.rationale, blocking),
        "citations": citations,
        "uncertainties": uncertainties,
    }


def _parse_explanation(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        explanation = Explanation.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型解释字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, explanation.citations)
    counts = context["counts"]
    fact = (
        f"领域层结果：{counts['total']} 项已登记、{counts['unresolved']} 项未结、"
        f"{counts['closed']} 项闭环；{counts['blocking']} 项阻断交付，"
        f"高风险未结 {counts['high_unresolved']} 项、退回 {counts['rejected_unresolved']} 项、"
        f"位置待确认 {counts['unlocated_unresolved']} 项。"
    )
    blocking = bool(counts["blocking"])
    points = [fact] + [_guard_delivery_text(str(item)[:500], blocking) for item in explanation.points]
    uncertainty = explanation.uncertainty
    if dropped:
        uncertainty = (uncertainty + "；" if uncertainty else "") + f"来源未定位：{', '.join(dropped)}"
    if not uncertainty:
        uncertainty = LIMITS
    return {
        "summary": _guard_delivery_text(explanation.summary, blocking),
        "points": points,
        "citations": citations,
        "uncertainty": uncertainty,
    }


def _append_block(body: str, text: str) -> str:
    if not text or text in body:
        return body
    room = MAX_TEXT - len(text) - 2
    if room <= 0:
        return text[:MAX_TEXT]
    return (body[:room].rstrip() + "\n\n" + text).strip()


def _replace_section(body: str, heading: str, content: str) -> str:
    """用领域层事实替换模型写的同名段落，避免模型改计数或交付结论。"""
    marker = f"## {heading}"
    lines = body.splitlines()
    out: list[str] = []
    skipping = False
    found = False
    for line in lines:
        if line.strip().startswith("## "):
            if line.strip() == marker:
                out.append(marker)
                out.append(content)
                out.append("")
                skipping = True
                found = True
                continue
            skipping = False
        if not skipping:
            out.append(line)
    if not found:
        out.append("")
        out.append(marker)
        out.append(content)
    return "\n".join(out).strip()


def _ensure_sections(body: str, context: dict[str, Any]) -> str:
    counts = context["counts"]
    blocking = bool(counts["blocking"])
    facts = (
        f"{counts['total']} 项已登记、{counts['unresolved']} 项未结、{counts['closed']} 项闭环；"
        f"{counts['blocking']} 项阻断交付。"
    )
    actions = _tool_handover_basis(context)["actions"]
    body = _guard_delivery_text(body, blocking)
    body = _replace_section(body, "当前巡检", facts)
    if blocking:
        body = _replace_section(body, "交付前必须处理", "；".join(actions))
    sections = [
        ("交付前必须处理", "；".join(actions) if actions else "按未结清单安排整改。"),
        (
            "交接给下一班",
            "交接本页、未结问题 CSV/Markdown、区域清单和每条问题的照片状态；任何状态改变仍需现场人员按原流程提交。",
        ),
        ("边界", LIMITS),
    ]
    for heading, content in sections:
        if f"## {heading}" not in body:
            body = _append_block(body, f"## {heading}\n{content}")
    if blocking and "可直接交付" in body:
        body = _append_block(body, "更正：当前仍有阻断项，不能写成“可直接交付”。")
    return body[:MAX_TEXT]


def _parse_memo(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        memo = Memo.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型生成字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, memo.citations)
    body = _ensure_sections(memo.body.strip(), context)
    if not body:
        raise ReviewError("模型没有生成可保存的巡检交接单")
    return {
        "title": memo.title,
        "body": body,
        "citations": citations,
        "dropped_sources": dropped,
        "saved_at": "",
        "edited_at": "",
    }


def run_review(
    snapshot: dict[str, Any],
    client: ModelClient,
    model_label: str = "",
    tool_executor: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    tool_call = tool_executor or execute_tool

    context = build_context(snapshot)
    public = _public_context(context)
    first = tool_call("walk_context", {}, context)
    history: list[dict[str, Any]] = [
        {
            "step": 1,
            "tool": "walk_context",
            "args": {},
            "summary": first["quick_summary"],
            "result": first,
        }
    ]
    stop_reason = "max_steps"
    for step_no in range(2, MAX_STEPS + 1):
        try:
            raw = client.plan_trace(public, history)
            decision = PlanDecision.model_validate(raw)
        except ModelError:
            raise
        except ValidationError:
            stop_reason = "invalid_action"
            break
        if decision.action == "finish":
            stop_reason = "finished"
            history.append(
                {
                    "step": step_no,
                    "tool": "finish",
                    "args": {},
                    "summary": decision.reason or "模型判断资料已足够，结束规划",
                    "result": {},
                }
            )
            break
        key_args = json.dumps(decision.args, ensure_ascii=False, sort_keys=True)
        if any(
            item["tool"] == decision.action
            and json.dumps(item.get("args", {}), ensure_ascii=False, sort_keys=True) == key_args
            for item in history
        ):
            stop_reason = "duplicate_action"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": "重复调用同一工具和参数，已停止",
                    "summary": "重复动作，已停止",
                }
            )
            break
        try:
            tool_result = tool_call(decision.action, decision.args, context)
        except ReviewError as exc:
            stop_reason = "tool_error"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": str(exc),
                    "summary": f"工具失败：{exc}",
                }
            )
            continue
        history.append(
            {
                "step": step_no,
                "tool": decision.action,
                "args": decision.args,
                "summary": str(tool_result.get("summary") or "工具返回结果"),
                "result": tool_result,
            }
        )
    judgment = _parse_judgment(client.judge_trace(public, history), context, history)
    explanation = _parse_explanation(client.explain_trace(public, history, judgment), context, history)
    memo = _parse_memo(client.generate_memo(public, history, judgment, explanation), context, history)
    severity_label_ = {
        "none": "本次巡检已清",
        "low": "可带条件交付",
        "medium": "先处理再交付",
        "high": "不能直接交付",
    }.get(judgment["severity"], judgment["severity"])
    return {
        "mode": "site-walk-review",
        "source_walk_id": context["walk_id"],
        "source": context["source"],
        "title": f"巡检复核 · {context['title']}",
        "status": context["status"],
        "status_label": context["status_label"],
        "revision": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_label": model_label,
        "sent_scope": {
            "fields": "巡检日期、区域、问题编号、标题、等级、状态、责任人、位置线索、照片有无、工具返回",
            "excluded": (
                "照片原图、照片文件名、现场描述全文、模型 Base URL、模型名、Key、设置文件、服务器路径和原始表单对象"
            ),
        },
        "judgment": judgment,
        "explanation": explanation,
        "memo": memo,
        "tool_trace": history,
        "stop_reason": stop_reason,
        "severity_label": severity_label_,
        "metrics": context["metrics"],
        "counts": context["counts"],
        "areas": context["areas"],
        "summary": f"{severity_label_} · {judgment['rationale'][:80]}",
    }


def review_markdown(review: dict[str, Any]) -> str:
    memo = review.get("memo") or {}
    judgment = review.get("judgment") or {}
    explanation = review.get("explanation") or {}
    lines = [
        f"# {memo.get('title', '巡检复核单')}",
        "",
        f"- 巡检：{review.get('source', {}).get('walk_id', '')}",
        f"- 判断：{review.get('severity_label', '')}",
        f"- 巡检状态：{review.get('status', '')}（{review.get('status_label', '')}）",
        "",
        "## 判断",
        "",
        str(judgment.get("rationale", "")),
        "",
    ]
    for item in judgment.get("uncertainties", []):
        lines.append(f"- 待核实：{item}")
    lines += ["", "### 判断引用", ""]
    for item in judgment.get("citations", []):
        lines.append(f"- `{item['source']}` · {item['label']}：{item['value']}")
    lines += ["", "## 解释", "", str(explanation.get("summary", "")), ""]
    for item in explanation.get("points", []):
        lines.append(f"- {item}")
    if explanation.get("uncertainty"):
        lines += ["", f"待核实：{explanation['uncertainty']}"]
    lines += ["", "## 工具轨迹", "", "| 步 | 工具 | 返回摘要 | 错误 |", "| --- | --- | --- | --- |"]
    for step in review.get("tool_trace", []):
        lines.append(
            f"| {step.get('step', '')} | `{step.get('tool', '')}` | "
            f"{str(step.get('summary', '')).replace('|', '/')} | {str(step.get('error', '') or '').replace('|', '/')} |"
        )
    lines += ["", "## 巡检交接单", "", str(memo.get("body", "")), ""]
    if memo.get("edited_at"):
        lines.append(f"最后编辑：{memo['edited_at']}")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "ALLOWED_TOOLS",
    "Citation",
    "Explanation",
    "Judgment",
    "Memo",
    "PlanDecision",
    "ReviewError",
    "build_context",
    "execute_tool",
    "review_markdown",
    "run_review",
]
