"""Site Walk 的产品文案、表单选项和主题。"""

from typing import Any

PRODUCT: dict[str, Any] = {
    "name": "Site Walk",
    "scope": "local",
    "slug": "site-walk",
    "pkg": "site_walk",
    "cn": "现场巡检",
    "kicker": "逐项可复验的现场问题单",
    "headline": "修完没有，回到原来那一格看。",
    "deck": "按区域登记问题、责任人和修前照片；复验只认同一个问题的修后证据，退回项继续留在现场。",
    "action": "登记现场问题",
    "secondary_action": "打开未结问题单",
    "steps": [
        "按区域登记问题",
        "拍照并分配责任人",
        "修后复验、退回或闭环",
    ],
    "areas": [
        {"code": "A", "name": "大堂与前台", "floor": "1F"},
        {"code": "B", "name": "走廊与卫生间", "floor": "2F"},
        {"code": "C", "name": "后场与仓库", "floor": "B1"},
    ],
    "categories": [
        {"value": "electrical", "label": "水电"},
        {"value": "plumbing", "label": "给排水"},
        {"value": "finish", "label": "装饰"},
        {"value": "fire", "label": "消防"},
        {"value": "other", "label": "其他"},
    ],
    "severities": [
        {"value": "high", "label": "高 · 影响交付"},
        {"value": "medium", "label": "中 · 需要处理"},
        {"value": "low", "label": "低 · 可排期"},
    ],
    "statuses": [
        {"value": "open", "label": "待修"},
        {"value": "fixed", "label": "待复验"},
        {"value": "rejected", "label": "复验退回"},
        {"value": "closed", "label": "已闭环"},
    ],
    "ai_fields": [
        {"name": "title", "label": "问题标题"},
        {"name": "description", "label": "现场现象"},
        {"name": "location_hint", "label": "位置线索"},
        {"name": "category", "label": "分类候选"},
        {"name": "severity", "label": "等级候选"},
        {"name": "owner", "label": "责任候选"},
    ],
    "sample": {
        "title": "后场踢脚线脱落",
        "description": "后场西侧门洞一段木质踢脚线整条翘起，长度约 2m，墙脚缝里能看到灰。",
        "location_hint": "B1 后场西侧门洞，靠近消防栓箱",
        "category": "finish",
        "severity": "low",
        "owner": "项目经理",
    },
    "theme": {
        "bg": "#e8e6de",
        "surface": "#fbfaf4",
        "ink": "#252a25",
        "muted": "#6d746a",
        "line": "#d2d3c7",
        "accent": "#c9681c",
        "accent2": "#2f5d4c",
        "radius": "10px",
        "font": '"Aptos", "Segoe UI", "Microsoft YaHei", sans-serif',
        "serif": '"Iowan Old Style", "Songti SC", "SimSun", serif',
    },
    "layout": "fieldbook",
}
