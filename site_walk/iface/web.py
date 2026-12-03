"""FastAPI + Jinja 页面装配：现场问题台、照片、复验和导出。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from site_walk.adapters.db import NotFound, RevisionConflict, init_db, store
from site_walk.adapters.media import ImageError, prepare_upload, resolve_photo
from site_walk.adapters.model_api import OpenAICompatibleClient
from site_walk.app import review_task, service
from site_walk.app.assistant import generate_draft
from site_walk.app.review import ReviewError, build_context, review_markdown
from site_walk.domain.export import item_row, unmatched_rows
from site_walk.domain.walk import DomainError, validate_new_item
from site_walk.iface.config import PRODUCT
from site_walk.iface.settings_store import SettingsError, SettingsStore
from site_walk.ports.model_client import ModelClient, ModelError

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = ROOT / "data" / "settings.json"
settings_store = SettingsStore(SETTINGS_PATH, default_unit="处")
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.globals["config_fingerprint"] = lambda: review_task.config_fingerprint(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_destination"] = lambda: review_task.destination_label(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_model"] = lambda: (settings_store.ai_config() or {}).get("model", "")
TEMPLATES.env.globals["p"] = PRODUCT
try:
    _dist_version = __import__("importlib.metadata", fromlist=["version"]).version
    PRODUCT["version"] = _dist_version(PRODUCT.get("slug") or PRODUCT["name"].lower())
except Exception:
    pass

app = FastAPI(title=PRODUCT["name"])
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
init_db()
store.ensure_seed()


def _display_name() -> str:
    return str(settings_store.read().get("display_name") or "本机巡检员")


def _notice(request: Request) -> tuple[str, str]:
    messages = {
        "fixed": "修后照片已保存，问题进入待复验。",
        "closed": "复验通过，问题已闭环并保留两次现场证据。",
        "rejected": "复验未通过，问题退回现场，修前照片仍在。",
        "located": "位置已补到区域，原问题记录和照片未改变。",
        "created": "现场问题已登记，可继续拍照或提交修后证据。",
        "settings": "设置已保存。",
    }
    ok = messages.get(request.query_params.get("ok", ""), "")
    error = request.query_params.get("error", "")
    return ok, error


def _base_context(request: Request, **extra: Any) -> dict[str, Any]:
    ok, error = _notice(request)
    return {"request": request, "p": PRODUCT, "ok": ok, "error": error, **extra}


def _detail(request: Request, item_id: str, *, error: str = "", status_code: int = 200):
    item = service.issue_detail(item_id)
    if item is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", _base_context(request, missing=item_id), status_code=404
        )
    return TEMPLATES.TemplateResponse(
        request,
        "item_detail.html",
        _base_context(request, item=item, locations=store.list_locations(), error=error, actor=_display_name()),
        status_code=status_code,
    )


def _new_form(
    request: Request, *, values: dict[str, Any] | None = None, error: str = "", draft: dict[str, Any] | None = None
):
    locations = store.list_locations()
    return TEMPLATES.TemplateResponse(
        request,
        "item_new.html",
        _base_context(
            request,
            values=values or {},
            locations=locations,
            error=error,
            draft=draft,
            actor=_display_name(),
        ),
    )


def _form_dict(form: Any) -> dict[str, str]:
    return {
        "title": str(form.get("title") or ""),
        "description": str(form.get("description") or ""),
        "owner": str(form.get("owner") or ""),
        "category": str(form.get("category") or ""),
        "severity": str(form.get("severity") or ""),
        "location_id": str(form.get("location_id") or ""),
        "location_note": str(form.get("location_note") or ""),
        "base_revision": str(form.get("base_revision") or ""),
        "note": str(form.get("note") or ""),
        "result": str(form.get("result") or ""),
    }


def _revision(value: str) -> int | None:
    return int(value) if value.strip().isdigit() else None


async def _upload(form: Any, name: str) -> dict[str, Any] | None:
    upload = form.get(name)
    if upload is None or not getattr(upload, "filename", ""):
        return None
    data = await upload.read()
    return prepare_upload(data, getattr(upload, "filename", ""))


def _discard_photo(photo: dict[str, Any] | None) -> None:
    if not photo:
        return
    for key in ("file_name", "thumb_name"):
        path = ROOT / "data" / "uploads" / str(photo.get(key) or "")
        if path.is_file():
            path.unlink(missing_ok=True)


REVIEW_KIND = "site-walk-review"


def _review_error(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _review_page(
    rec: dict[str, Any],
    *,
    memo_title: str | None = None,
    memo_body: str | None = None,
    conflict: bool = False,
    error: dict[str, str] | None = None,
    notice: str = "",
    revision: int | None = None,
) -> dict[str, Any]:
    review = rec["result"]
    memo = dict(review.get("memo") or {})
    if memo_title is not None:
        memo["title"] = memo_title
    if memo_body is not None:
        memo["body"] = memo_body
    return {
        "rec": rec,
        "review": review,
        "memo": memo,
        "revision": revision if revision is not None else int(review.get("revision", 1) or 1),
        "conflict": conflict,
        "error": error,
        "notice": notice,
    }


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    snapshot = service.workbench()
    return TEMPLATES.TemplateResponse(request, "landing.html", _base_context(request, snapshot=snapshot))


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request, area: str = "", status: str = "", q: str = ""):
    snapshot = service.workbench(query=q, area_id=area, status=status)
    return TEMPLATES.TemplateResponse(
        request,
        "workbench.html",
        _base_context(request, snapshot=snapshot, filters={"area": area, "status": status, "q": q}),
    )


@app.get("/app/items", response_class=HTMLResponse)
def item_list(request: Request, area: str = "", status: str = "", q: str = ""):
    items = service.all_items(query=q, area_id=area, status=status)
    return TEMPLATES.TemplateResponse(
        request,
        "items.html",
        _base_context(
            request, items=items, locations=store.list_locations(), filters={"area": area, "status": status, "q": q}
        ),
    )


@app.get("/app/areas/{area_id}", response_class=HTMLResponse)
def area_page(request: Request, area_id: str):
    area = service.area_detail(area_id)
    if area is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", _base_context(request, missing=area_id), status_code=404
        )
    return TEMPLATES.TemplateResponse(
        request, "area.html", _base_context(request, area=area, locations=store.list_locations())
    )


@app.get("/app/items/new", response_class=HTMLResponse)
def new_item_page(request: Request):
    draft = None
    values: dict[str, Any] = {}
    area_id = request.query_params.get("area", "")
    if area_id and store.get_location(area_id):
        values["location_id"] = area_id
    draft_id = request.query_params.get("draft", "")
    if draft_id:
        draft = store.get_draft(draft_id)
        if draft:
            fields = draft["fields"]
            values = {
                "title": fields.get("title", ""),
                "description": fields.get("description", ""),
                "location_note": fields.get("location_hint", ""),
                "category": fields.get("category", ""),
                "severity": fields.get("severity", ""),
                "owner": fields.get("owner", ""),
            }
    return _new_form(request, values=values, draft=draft)


@app.post("/app/items/new")
async def create_item(request: Request):
    form = await request.form()
    values = _form_dict(form)
    photo = None
    try:
        data = validate_new_item(values, store.list_locations())
    except DomainError as exc:
        return _new_form(request, values=values, error=str(exc))
    try:
        photo = await _upload(form, "before_photo")
        item = service.create_issue(data, photo)
    except ImageError as exc:
        _discard_photo(photo)
        return _new_form(request, values=values, error=str(exc))
    return RedirectResponse(f"/app/items/{item['id']}?ok=created", status_code=303)


@app.get("/app/items/{item_id}.csv", response_class=PlainTextResponse)
def item_csv(item_id: str):
    item = service.issue_detail(item_id)
    if item is None:
        return PlainTextResponse("问题不存在", status_code=404)
    rows = [item_row(item, store.list_locations())]
    header = list(rows[0].keys()) if rows else []
    out = []
    if header:
        out.append(",".join(header))
        for row in rows:
            out.append(",".join(_csv_cell(row[col]) for col in header))
    return PlainTextResponse(
        "\n".join(out) + "\n",
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{item_id}.csv"'},
    )


@app.get("/app/items/{item_id}.md", response_class=PlainTextResponse)
def item_md(item_id: str):
    item = service.issue_detail(item_id)
    if item is None:
        return PlainTextResponse("问题不存在", status_code=404)
    lines = [
        f"# {item['id']} · {item['title']}",
        "",
        f"- 区域：{item['area_label']}",
        f"- 位置：{item['location_note'] or '未填写'}",
        f"- 等级：{item['severity_label']}；分类：{item['category_label']}；责任人：{item['owner']}",
        f"- 状态：{item['status_label']}",
        "",
        "## 现场说明",
        item["description"],
        "",
        "## 复验记录",
    ]
    for event in item["events"]:
        lines.append(
            f"- {event['created_at'].strftime('%Y-%m-%d %H:%M')} · {event['label']} · {event['note']}"
            f"（{event['inspector'] or '现场人员'}）"
        )
    if not item["events"]:
        lines.append("- 尚无复验记录。")
    lines += ["", f"修前照片：{item['before_url'] or '缺图'}", f"修后照片：{item['after_url'] or '缺图'}"]
    return PlainTextResponse(
        "\n".join(lines) + "\n",
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{item_id}.md"'},
    )


@app.get("/app/items/{item_id}", response_class=HTMLResponse)
def item_page(request: Request, item_id: str):
    return _detail(request, item_id)


@app.post("/app/items/{item_id}/fix")
async def record_fix(request: Request, item_id: str):
    form = await request.form()
    values = _form_dict(form)
    photo = None
    try:
        photo = await _upload(form, "after_photo")
        if photo is None:
            raise DomainError("请上传修后照片。")
        service.submit_fix(item_id, photo, values["note"], _display_name(), _revision(values["base_revision"]))
    except RevisionConflict:
        _discard_photo(photo)
        return _detail(request, item_id, error="问题已被其他人更新，请刷新后再提交。", status_code=409)
    except (ImageError, DomainError, NotFound) as exc:
        _discard_photo(photo)
        return _detail(request, item_id, error=str(exc), status_code=400)
    return RedirectResponse(f"/app/items/{item_id}?ok=fixed", status_code=303)


@app.post("/app/items/{item_id}/inspect")
async def record_inspection(request: Request, item_id: str):
    form = await request.form()
    values = _form_dict(form)
    evidence = None
    try:
        evidence = await _upload(form, "evidence_photo")
        item = service.submit_inspection(
            item_id,
            result=values["result"],
            note=values["note"],
            evidence=evidence,
            inspector=_display_name(),
            expected_revision=_revision(values["base_revision"]),
        )
    except RevisionConflict:
        _discard_photo(evidence)
        return _detail(request, item_id, error="问题已被其他人更新，请刷新后再提交。", status_code=409)
    except (ImageError, DomainError, NotFound) as exc:
        _discard_photo(evidence)
        return _detail(request, item_id, error=str(exc), status_code=400)
    return RedirectResponse(
        f"/app/items/{item_id}?ok={'closed' if item['status'] == 'closed' else 'rejected'}", status_code=303
    )


@app.post("/app/items/{item_id}/location")
async def set_location(request: Request, item_id: str):
    form = await request.form()
    values = _form_dict(form)
    try:
        service.assign_location(
            item_id,
            values["location_id"],
            values["note"] or values["location_note"],
            _display_name(),
            _revision(values["base_revision"]),
        )
    except RevisionConflict:
        return _detail(request, item_id, error="问题已被其他人更新，请刷新后再提交。", status_code=409)
    except (DomainError, NotFound) as exc:
        return _detail(request, item_id, error=str(exc), status_code=400)
    return RedirectResponse(f"/app/items/{item_id}?ok=located", status_code=303)


@app.get("/app/report", response_class=HTMLResponse)
def report(request: Request):
    items = service.all_items()
    rows = unmatched_rows(items, store.list_locations())
    return TEMPLATES.TemplateResponse(
        request,
        "report.html",
        _base_context(request, walk=store.get_walk(), rows=rows, summary=service.workbench()["summary"]),
    )


@app.get("/app/export/unresolved.csv", response_class=PlainTextResponse)
def export_unresolved_csv():
    csv_text, _ = service.export_rows()
    return PlainTextResponse(
        csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="site-walk-unresolved.csv"'},
    )


@app.get("/app/export/unresolved.md", response_class=PlainTextResponse)
def export_unresolved_md():
    _, markdown = service.export_rows()
    return PlainTextResponse(
        markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="site-walk-unresolved.md"'},
    )


def _walk_token(snapshot: dict[str, Any]) -> str:
    return str(int((snapshot.get("walk") or {}).get("revision", 1)))


def _drive_task(state: dict[str, Any], snapshot: dict[str, Any], config: dict[str, str]) -> dict[str, Any]:
    def save(st: dict[str, Any], expected: int) -> None:
        review_task.save_task(st, expected)

    state = review_task.drive(
        state, snapshot, build_model_client(config), config, save, source_version=_walk_token(snapshot)
    )
    expected = int(state["version"])
    state["version"] = expected + 1
    review_task.save_task(state, expected)
    return state


def _save_completed_review(state: dict[str, Any]) -> str:
    if state.get("review_id"):
        return str(state["review_id"])
    review = dict(state.get("result") or {})
    review_id = f"walk-review-{state['task_id']}"
    if store.get_review(review_id) is None:
        store.save_review(str(state["run_id"]), review, review_id)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["review_id"] = review_id
    review_task.save_task(state, expected)
    return review_id


@app.get("/app/review", response_class=HTMLResponse)
def review_consent(request: Request):
    try:
        snapshot = service.review_snapshot()
        board = build_context(snapshot)
    except (NotFound, ReviewError) as exc:
        return PlainTextResponse(f"还没有可复核的巡检：{exc}", status_code=404)
    return TEMPLATES.TemplateResponse(
        request,
        "review_consent.html",
        _base_context(request, walk=snapshot["walk"], board=board, ai=settings_store.ai_view(), error=None),
    )


@app.post("/app/review")
async def review_run(request: Request):
    try:
        snapshot = service.review_snapshot()
        board = build_context(snapshot)
    except (NotFound, ReviewError) as exc:
        return PlainTextResponse(f"这次巡检不能做 AI 复核：{exc}", status_code=404)
    form = await request.form()
    if str(form.get("confirm_send") or "") != "yes":
        return TEMPLATES.TemplateResponse(
            request,
            "review_consent.html",
            _base_context(
                request,
                walk=snapshot["walk"],
                board=board,
                ai=settings_store.ai_view(),
                error=_review_error("not_confirmed", "没有确认发送范围；没有向模型发请求。"),
            ),
            status_code=400,
        )
    view = settings_store.ai_view()
    if not view["configured"]:
        return TEMPLATES.TemplateResponse(
            request,
            "review_consent.html",
            _base_context(
                request,
                walk=snapshot["walk"],
                board=board,
                ai=view,
                error=_review_error("not_configured", "尚未保存完整的模型地址、模型名和 Key；巡检台账没有变化。"),
            ),
            status_code=422,
        )
    try:
        config = settings_store.ai_config()
        if config is None or str(form.get("config_fingerprint") or "") != review_task.config_fingerprint(config):
            return PlainTextResponse("确认页已过期；请重新打开确认页后再发送。", status_code=409)
        if config is None:
            raise ReviewError("模型 Key 无法读取；请重新录入。")
        walk = snapshot["walk"]
        token = _walk_token(snapshot)
        state = review_task.new_task(walk, config, f"review:{walk['id']}:{token}", token)
        state, _created = review_task.create_task(state)
        if state["status"] == "done":
            return RedirectResponse(f"/app/reviews/{_save_completed_review(state)}?created=1", status_code=303)
        state = await run_in_threadpool(_drive_task, state, snapshot, config)
        if state["status"] != "done":
            return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)
        return RedirectResponse(f"/app/reviews/{_save_completed_review(state)}?created=1", status_code=303)
    except ModelError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "review_consent.html",
            _base_context(
                request,
                walk=snapshot["walk"],
                board=board,
                ai=view,
                error=_review_error(exc.code, exc.message),
            ),
            status_code=422,
        )
    except (ReviewError, SettingsError) as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "review_consent.html",
            _base_context(
                request,
                walk=snapshot["walk"],
                board=board,
                ai=view,
                error=_review_error("review_error", str(exc)),
            ),
            status_code=422,
        )


@app.get("/app/review-tasks/{task_id}", response_class=HTMLResponse)
def review_task_page(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return PlainTextResponse("复核任务不存在", status_code=404)
    return TEMPLATES.TemplateResponse(request, "review_task.html", {"task": state})


@app.post("/app/review-tasks/{task_id}/advance")
def review_task_advance(task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    try:
        snapshot = service.review_snapshot()
    except (NotFound, ReviewError):
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] == "done":
        return RedirectResponse(f"/app/reviews/{_save_completed_review(state)}?created=1", status_code=303)
    if state["status"] in ("paused", "failed"):
        try:
            review_task.resume_task(state)
        except review_task.TaskConflict:
            pass
        state = review_task.get_task(task_id) or state

    try:
        state = _drive_task(state, snapshot, config)
    except review_task.TaskConflict:
        state = review_task.get_task(task_id) or state
    if state["status"] == "done":
        return RedirectResponse(f"/app/reviews/{_save_completed_review(state)}?created=1", status_code=303)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/cancel")
def review_task_cancel(task_id: str):
    state = review_task.get_task(task_id)
    if state is not None and state["status"] in ("running", "paused", "failed"):
        try:
            review_task.cancel_task(state, int(state["version"]))
        except review_task.TaskConflict:
            pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/reconfirm")
def review_task_reconfirm(task_id: str, config_fingerprint: str = Form("")):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] != "config_changed":
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开任务页后再确认。", status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["config_fingerprint"] = review_task.config_fingerprint(config)
    state["destination"] = review_task.destination_label(config)
    state["model_label"] = config["model"]
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    state["last_error"] = ""
    review_task.save_task(state, expected)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.post("/app/review-tasks/{task_id}/resume")
def review_task_resume(task_id: str):
    state = review_task.get_task(task_id)
    if state is not None:
        try:
            review_task.resume_task(state)
        except review_task.TaskConflict:
            pass
    return review_task_advance(task_id)


@app.get("/app/reviews/{review_id}", response_class=HTMLResponse)
def review_detail(request: Request, review_id: str):
    rec = store.get_review(review_id)
    if rec is None:
        return PlainTextResponse("复核记录不存在", status_code=404)
    return TEMPLATES.TemplateResponse(
        request,
        "review.html",
        _review_page(
            rec,
            notice=(
                "模型已完成复核。"
                if request.query_params.get("created") == "1"
                else "复核单已保存。"
                if request.query_params.get("saved") == "1"
                else ""
            ),
        ),
    )


@app.post("/app/reviews/{review_id}/memo")
async def review_memo_save(request: Request, review_id: str):
    rec = store.get_review(review_id)
    if rec is None:
        return PlainTextResponse("复核记录不存在", status_code=404)
    form = await request.form()
    title = str(form.get("memo_title") or "").strip()
    body = str(form.get("memo_body") or "").strip()
    try:
        expected = int(str(form.get("expected_revision") or "0"))
    except ValueError:
        expected = 0
    review = rec["result"]
    current = int(rec.get("revision", 1) or 1)
    if expected != current:
        return TEMPLATES.TemplateResponse(
            request,
            "review.html",
            _review_page(
                rec,
                memo_title=title,
                memo_body=body,
                conflict=True,
                revision=current,
                error=_review_error("revision_conflict", "这个页面已过期；已保留你这次输入，并回填当前版本号。"),
            ),
            status_code=409,
        )
    if not title or not body:
        return TEMPLATES.TemplateResponse(
            request,
            "review.html",
            _review_page(
                rec,
                memo_title=title,
                memo_body=body,
                error=_review_error("empty_memo", "复核单标题和正文都不能为空。"),
            ),
            status_code=400,
        )
    if len(title) > 160 or len(body) > 6000:
        return TEMPLATES.TemplateResponse(
            request,
            "review.html",
            _review_page(
                rec,
                memo_title=title[:160],
                memo_body=body[:6000],
                error=_review_error("memo_too_long", "复核单标题最多 160 字，正文最多 6000 字。"),
            ),
            status_code=400,
        )
    missing = [
        heading for heading in ("当前巡检", "交付前必须处理", "交接给下一班", "边界") if f"## {heading}" not in body
    ]
    if missing:
        return TEMPLATES.TemplateResponse(
            request,
            "review.html",
            _review_page(
                rec,
                memo_title=title,
                memo_body=body,
                error=_review_error("missing_sections", "复核单缺少段落：" + "、".join(missing)),
            ),
            status_code=400,
        )
    memo = dict(review.get("memo") or {})
    memo["title"] = title
    memo["body"] = body
    memo["edited_at"] = datetime.now(timezone.utc).isoformat()
    review["memo"] = memo
    review["revision"] = current + 1
    try:
        store.update_review(review_id, review, current)
    except RevisionConflict:
        latest = store.get_review(review_id)
        latest_revision = int((latest or {}).get("revision", current) or current)
        return TEMPLATES.TemplateResponse(
            request,
            "review.html",
            _review_page(
                latest or rec,
                memo_title=title,
                memo_body=body,
                conflict=True,
                revision=latest_revision,
                error=_review_error("revision_conflict", "复核单已被其他人更新；已保留你这次输入。"),
            ),
            status_code=409,
        )
    return RedirectResponse(f"/app/reviews/{review_id}?saved=1", status_code=303)


@app.get("/app/reviews/{review_id}/export.md", response_class=PlainTextResponse)
def review_export(review_id: str):
    rec = store.get_review(review_id)
    if rec is None:
        return PlainTextResponse("复核记录不存在", status_code=404)
    return PlainTextResponse(
        review_markdown(rec["result"]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{review_id}.md"'},
    )


@app.get("/app/assistant", response_class=HTMLResponse)
def assistant_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        _base_context(request, ai=settings_store.ai_view(), text="", proposal=None, draft_id="", error=""),
    )


@app.post("/app/assistant")
async def assistant_run(request: Request):
    form = await request.form()
    text = str(form.get("text") or "")
    ai = settings_store.ai_view()
    try:
        config = settings_store.ai_config()
        if config is None:
            raise SettingsError("尚未保存完整的 Base URL、模型名和 Key；请先到模型设置，或手动登记。")
        client = build_model_client(config)
        draft = generate_draft(text, client, config["model"])
        saved = store.save_draft(draft["fields"], "", config["model"])
        draft["draft_id"] = saved["draft_id"]
    except SettingsError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "assistant.html",
            _base_context(request, ai=ai, text=text, proposal=None, draft_id="", error=str(exc)),
        )
    except ModelError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "assistant.html",
            _base_context(request, ai=ai, text=text, proposal=None, draft_id="", error=exc.message),
        )
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        _base_context(request, ai=ai, text=text, proposal=draft, draft_id=draft["draft_id"], error=""),
    )


@app.get("/app/me", response_class=HTMLResponse)
def me(request: Request):
    return TEMPLATES.TemplateResponse(request, "me.html", _base_context(request, settings=settings_store.read()))


@app.get("/app/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request, "settings.html", _base_context(request, settings=settings_store.read(), ai=settings_store.ai_view())
    )


@app.post("/app/settings")
def save_profile(display_name: str = Form("本机巡检员"), unit: str = Form("处")):
    settings_store.save_profile(display_name, unit)
    return RedirectResponse("/app/settings?ok=settings", status_code=303)


@app.get("/app/settings/ai", response_class=HTMLResponse)
def ai_settings_page(request: Request, saved: int = 0):
    return TEMPLATES.TemplateResponse(
        request, "settings_ai.html", _base_context(request, ai=settings_store.ai_view(), saved=bool(saved))
    )


@app.post("/app/settings/ai")
def save_ai(base_url: str = Form(""), model: str = Form(""), api_key: str = Form("")):
    settings_store.save_ai(base_url, model, api_key)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/test")
def test_ai(request: Request):
    config = settings_store.ai_config()
    if config is None:
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            _base_context(
                request, ai=settings_store.ai_view(), error="先保存 Base URL、模型名和 Key，再测试", saved=False
            ),
        )
    try:
        OpenAICompatibleClient(config["base_url"], config["model"], config["api_key"]).test_connection()
    except ModelError as exc:
        settings_store.mark_test(False, exc.message)
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            _base_context(request, ai=settings_store.ai_view(), error=exc.message, saved=False),
        )
    settings_store.mark_test(True)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/delete-key")
def delete_ai_key():
    settings_store.delete_key()
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.get("/app/records")
def legacy_records():
    return RedirectResponse("/app/items", status_code=303)


@app.get("/app/records/{record_id}")
def legacy_record(record_id: str):
    return RedirectResponse("/app/items", status_code=303)


@app.get("/app/run")
def legacy_run():
    return RedirectResponse("/app/items/new", status_code=303)


@app.get("/media/{name}")
def media(name: str):
    path = resolve_photo(name, thumb=name.endswith("-thumb.jpg"))
    if path is None:
        return PlainTextResponse("图片不存在", status_code=404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return TEMPLATES.TemplateResponse(request, "help.html", _base_context(request))


def _csv_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    if any(ch in text for ch in ',"\n\r'):
        return '"' + text.replace('"', '""') + '"'
    return text


@app.get("/health")
def health():
    return {"ok": True, "time": datetime.now().astimezone().isoformat()}


__all__ = ["app", "build_model_client"]


def build_model_client(config: dict[str, str]) -> ModelClient:
    return OpenAICompatibleClient(
        config["base_url"], config["model"], config["api_key"], ROOT / "prompts" / "site-walk_extract.md"
    )
