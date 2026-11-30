"""AI 字段草稿：模型只提出候选，保存仍走原校验与正式提交。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from site_walk.domain.walk import CATEGORY_LABELS, SEVERITY_LABELS
from site_walk.ports.model_client import ModelClient, ModelError

FIELD_SPECS = [
    {"name": "title", "label": "问题标题"},
    {"name": "description", "label": "现场现象"},
    {"name": "location_hint", "label": "位置线索"},
    {"name": "category", "label": "分类候选"},
    {"name": "severity", "label": "等级候选"},
    {"name": "owner", "label": "责任候选"},
]
CATEGORY_VALUES = set(CATEGORY_LABELS)
SEVERITY_VALUES = set(SEVERITY_LABELS)


class Extraction(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    missing: list[Any] = Field(default_factory=list)
    notes: list[Any] = Field(default_factory=list)


def _missing_text(item: Any) -> str:
    if isinstance(item, dict):
        field = str(item.get("field") or "").strip()
        reason = str(item.get("reason") or "模型未提供").strip()
        return f"{field}：{reason}" if field else reason
    return str(item)


def generate_draft(text: str, client: ModelClient, model_label: str = "") -> dict[str, Any]:
    if not text.strip():
        raise ModelError("empty_input", "请先粘贴或输入需要提取的现场说明")
    payload = client.propose_fields(text.strip())
    extraction = Extraction.model_validate(payload)
    fields: dict[str, str] = {}
    proposals: list[dict[str, str]] = []
    missing: list[str] = []
    for spec in FIELD_SPECS:
        name = str(spec["name"])
        raw = extraction.fields.get(name)
        if raw is None or str(raw).strip() == "":
            missing.append(f"{spec['label']}：模型未提供，待确认")
            continue
        value = " ".join(str(raw).split())[:600]
        if name == "category" and value not in CATEGORY_VALUES:
            missing.append(f"{spec['label']}：候选「{value}」不在可选分类，需人工选择")
            continue
        if name == "severity" and value not in SEVERITY_VALUES:
            missing.append(f"{spec['label']}：候选「{value}」不在可选等级，需人工选择")
            continue
        fields[name] = value
        proposals.append(
            {
                "field": name,
                "label": str(spec["label"]),
                "value": value,
                "status": "待确认",
                "source": model_label or "模型输出",
            }
        )
    for item in extraction.missing:
        text_item = _missing_text(item)
        if text_item and text_item not in missing:
            missing.append(text_item)
    for note in extraction.notes:
        text_note = str(note).strip()
        if text_note and text_note not in missing:
            missing.append(f"说明：{text_note}")
    summary = f"识别 {len(fields)} 个字段；{len(proposals)} 个候选待核对，{len(missing)} 项缺失。"
    return {
        "fields": fields,
        "field_proposals": proposals,
        "missing": missing,
        "notes": [str(n) for n in extraction.notes],
        "summary": summary,
        "ready": bool(fields),
        "needs_review": True,
        "model_label": model_label,
    }


__all__ = ["generate_draft", "Extraction"]
