"""SQLite 适配器：问题、照片和复验事件的事务读写。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("SITE_WALK_DB", str(ROOT / "data" / "site-walk.db")))
BUSINESS_TZ = timezone(timedelta(hours=8))


def business_now() -> datetime:
    return datetime.now(BUSINESS_TZ).replace(microsecond=0)


class Base(DeclarativeBase):
    pass


class Record(Base):
    """AI 复核任务检查点（review_tasks 表）。"""

    __tablename__ = "review_tasks"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Walk(Base):
    __tablename__ = "walks"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    site: Mapped[str] = mapped_column(String(160))
    scheduled_on: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), default="walk")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Location(Base):
    __tablename__ = "locations"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    walk_id: Mapped[str] = mapped_column(String(24), ForeignKey("walks.id"), index=True)
    code: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(80))
    floor: Mapped[str] = mapped_column(String(20), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PunchItem(Base):
    __tablename__ = "punch_items"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    walk_id: Mapped[str] = mapped_column(String(24), ForeignKey("walks.id"), index=True)
    location_id: Mapped[str | None] = mapped_column(String(24), ForeignKey("locations.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text())
    category: Mapped[str] = mapped_column(String(20), default="other")
    severity: Mapped[str] = mapped_column(String(12), default="medium")
    owner: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    location_note: Mapped[str] = mapped_column(String(200), default="")
    before_photo: Mapped[str] = mapped_column(String(120), default="")
    after_photo: Mapped[str] = mapped_column(String(120), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InspectionEvent(Base):
    __tablename__ = "inspection_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    item_id: Mapped[str] = mapped_column(String(24), ForeignKey("punch_items.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="inspect")
    result: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(300), default="")
    evidence_photo: Mapped[str] = mapped_column(String(120), default="")
    inspector: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    item_id: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    phase: Mapped[str] = mapped_column(String(16), index=True)
    file_name: Mapped[str] = mapped_column(String(120))
    thumb_name: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(16), default="upload")
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    byte_size: Mapped[int] = mapped_column(Integer)
    original_name: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssistantDraft(Base):
    __tablename__ = "assistant_drafts"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text(), default="")
    model_label: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WalkReview(Base):
    __tablename__ = "walk_reviews"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    walk_id: Mapped[str] = mapped_column(String(24), ForeignKey("walks.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RevisionConflict(Exception):
    """用户拿着旧页面提交时返回可恢复的 409。"""


class NotFound(Exception):
    pass


DB_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}", future=True, connect_args={"timeout": 30})


@event.listens_for(engine, "connect")
def _pragmas(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()


@event.listens_for(engine, "begin")
def _immediate(conn):  # type: ignore[no-untyped-def]
    conn.exec_driver_sql("BEGIN IMMEDIATE")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def _alembic_config():
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{DB_PATH.as_posix()}")
    return config


def init_db() -> None:
    from alembic import command

    command.upgrade(_alembic_config(), "head")


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return business_now()
    return value.replace(tzinfo=BUSINESS_TZ) if value.tzinfo is None else value.astimezone(BUSINESS_TZ)


def _walk_dict(row: Walk) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "site": row.site,
        "scheduled_on": row.scheduled_on,
        "status": row.status,
        "revision": row.revision,
        "created_at": _aware(row.created_at),
        "updated_at": _aware(row.updated_at),
    }


def _location_dict(row: Location) -> dict[str, Any]:
    return {
        "id": row.id,
        "walk_id": row.walk_id,
        "code": row.code,
        "name": row.name,
        "floor": row.floor,
        "sort": row.sort,
        "created_at": _aware(row.created_at),
    }


def _item_dict(row: PunchItem, area: Location | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "walk_id": row.walk_id,
        "location_id": row.location_id,
        "title": row.title,
        "description": row.description,
        "category": row.category,
        "severity": row.severity,
        "owner": row.owner,
        "status": row.status,
        "location_note": row.location_note,
        "before_photo": row.before_photo,
        "after_photo": row.after_photo,
        "revision": row.revision,
        "created_at": _aware(row.created_at),
        "updated_at": _aware(row.updated_at),
        "area_code": area.code if area else "",
        "area_name": area.name if area else "",
        "area_floor": area.floor if area else "",
    }


def _event_dict(row: InspectionEvent) -> dict[str, Any]:
    return {
        "id": row.id,
        "item_id": row.item_id,
        "kind": row.kind,
        "result": row.result,
        "note": row.note,
        "evidence_photo": row.evidence_photo,
        "inspector": row.inspector,
        "created_at": _aware(row.created_at),
    }


def _media_dict(row: MediaAsset) -> dict[str, Any]:
    return {
        "id": row.id,
        "item_id": row.item_id,
        "phase": row.phase,
        "file_name": row.file_name,
        "thumb_name": row.thumb_name,
        "source": row.source,
        "sha256": row.sha256,
        "width": row.width,
        "height": row.height,
        "byte_size": row.byte_size,
        "original_name": row.original_name,
        "created_at": _aware(row.created_at),
    }


def _review_dict(row: WalkReview) -> dict[str, Any]:
    return {
        "id": row.id,
        "walk_id": row.walk_id,
        "status": row.status,
        "result": row.result,
        "revision": row.revision,
        "created_at": _aware(row.created_at),
        "updated_at": _aware(row.updated_at),
    }


class SqlStore:
    def ensure_seed(self) -> None:
        from site_walk.adapters.media import ensure_sample_thumbs, sample_photo

        ensure_sample_thumbs()
        with SessionLocal.begin() as db:
            if db.scalar(select(Walk.id).limit(1)):
                return
            when = datetime(2026, 11, 30, 8, 20, tzinfo=BUSINESS_TZ)
            walk = Walk(
                id="walk-001",
                name="云栖里商业街交付巡检",
                site="云栖里 B 座 1F–B1",
                scheduled_on="2026-11-30",
                status="walk",
                revision=1,
                created_at=when,
                updated_at=when,
            )
            db.add(walk)
            db.flush()
            locations = [
                Location(
                    id="area-a", walk_id=walk.id, code="A", name="大堂与前台", floor="1F", sort=1, created_at=when
                ),
                Location(
                    id="area-b", walk_id=walk.id, code="B", name="走廊与卫生间", floor="2F", sort=2, created_at=when
                ),
                Location(
                    id="area-c", walk_id=walk.id, code="C", name="后场与仓库", floor="B1", sort=3, created_at=when
                ),
            ]
            db.add_all(locations)
            db.flush()

            items = [
                (
                    "SW-001",
                    "area-a",
                    "玻璃门闭合时有异响",
                    "推门到 30° 时右侧合页有金属摩擦声，闭合后门扇回弹；需要拆开合页复查。",
                    "other",
                    "high",
                    "五金组",
                    "open",
                    "A 区大堂东侧双开玻璃门",
                    "sw-001-before.jpg",
                    "",
                ),
                (
                    "SW-002",
                    "area-a",
                    "前台插座面板缺盖",
                    "前台左侧插座只剩底盒，内部线缆可见，需断电后补装面板并做通电测试。",
                    "electrical",
                    "medium",
                    "水电组",
                    "open",
                    "A 区前台左侧墙面 30cm 高处",
                    "sw-002-before.jpg",
                    "",
                ),
                (
                    "SW-003",
                    "area-b",
                    "走廊阳角修补色差",
                    "B2 电梯厅右转第二个阳角，批腻子后补漆，1.5m 外仍能看见偏深色块。",
                    "finish",
                    "medium",
                    "油漆组",
                    "rejected",
                    "B 区 2F 电梯厅右转第二个阳角",
                    "sw-003-before.jpg",
                    "sw-003-after.jpg",
                ),
                (
                    "SW-004",
                    "area-b",
                    "卫生间地漏返味",
                    "男卫第二个地漏没有水封，开启排风后仍有异味，需要拆盖检查存水弯。",
                    "plumbing",
                    "high",
                    "水电组",
                    "open",
                    "B 区 2F 男卫第二个地漏",
                    "sw-004-before.jpg",
                    "",
                ),
                (
                    "SW-005",
                    "area-c",
                    "仓库通道被周转箱占用",
                    "B1 仓库西侧通道堆了 3 只周转箱，叉车无法通过；清理后复测通道宽度。",
                    "other",
                    "low",
                    "仓储组",
                    "closed",
                    "C 区 B1 仓库西侧主通道",
                    "sw-005-before.jpg",
                    "sw-005-after.jpg",
                ),
                (
                    "SW-006",
                    None,
                    "后场踢脚线脱落",
                    "后场西侧门洞一段踢脚线整段翘起，长度约 2m；位置来自电话口述，柱号待现场确认。",
                    "finish",
                    "low",
                    "项目经理",
                    "open",
                    "后场西侧门洞，具体柱号待现场确认",
                    "sw-006-before.jpg",
                    "",
                ),
            ]
            media_rows = []
            for (
                item_id,
                location_id,
                title,
                description,
                category,
                severity,
                owner,
                status,
                location_note,
                before,
                after,
            ) in items:
                db.add(
                    PunchItem(
                        id=item_id,
                        walk_id=walk.id,
                        location_id=location_id,
                        title=title,
                        description=description,
                        category=category,
                        severity=severity,
                        owner=owner,
                        status=status,
                        location_note=location_note,
                        before_photo=before,
                        after_photo=after,
                        revision=2 if status in {"closed", "rejected"} else 1,
                        created_at=when,
                        updated_at=when,
                    )
                )
                if before:
                    media_rows.append(self._media_row(sample_photo(before), item_id, "before", when))
                if after:
                    media_rows.append(self._media_row(sample_photo(after), item_id, "after", when))

            db.flush()
            db.add_all(media_rows)
            db.flush()
            db.add(
                InspectionEvent(
                    item_id="SW-003",
                    kind="inspect",
                    result="fail",
                    note="修补处比原墙深一度，1.5m 外可见色差，退回重做。",
                    evidence_photo="sw-003-after.jpg",
                    inspector="交付主管",
                    created_at=datetime(2026, 11, 30, 10, 5, tzinfo=BUSINESS_TZ),
                )
            )
            db.add(
                InspectionEvent(
                    item_id="SW-005",
                    kind="inspect",
                    result="pass",
                    note="通道已清空，实测宽度 1.2m，可通行。",
                    evidence_photo="sw-005-after.jpg",
                    inspector="交付主管",
                    created_at=datetime(2026, 11, 30, 10, 40, tzinfo=BUSINESS_TZ),
                )
            )

    @staticmethod
    def _media_row(photo: dict[str, Any], item_id: str, phase: str, now: datetime) -> MediaAsset:
        return MediaAsset(
            id=f"media-{item_id}-{phase}-{photo['file_name'][:20]}",
            item_id=item_id,
            phase=phase,
            file_name=photo["file_name"],
            thumb_name=photo["thumb_name"],
            source=photo["source"],
            sha256=photo["sha256"],
            width=photo["width"],
            height=photo["height"],
            byte_size=photo["byte_size"],
            original_name=photo.get("original_name", ""),
            created_at=now,
        )

    def get_walk(self) -> dict[str, Any]:
        with SessionLocal() as db:
            row = db.scalar(select(Walk).order_by(Walk.created_at))
            if row is None:
                raise NotFound("巡检项目不存在")
            return _walk_dict(row)

    def list_locations(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(Location).order_by(Location.sort, Location.code)).all()
            return [_location_dict(row) for row in rows]

    def get_location(self, location_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Location, location_id)
            return _location_dict(row) if row else None

    def list_items(self, *, area_id: str = "", status: str = "", query: str = "") -> list[dict[str, Any]]:
        with SessionLocal() as db:
            stmt = select(PunchItem).order_by(PunchItem.id)
            if area_id:
                stmt = stmt.where(PunchItem.location_id == area_id)
            if status:
                stmt = stmt.where(PunchItem.status == status)
            rows = db.scalars(stmt).all()
            locations = {row.id: row for row in db.scalars(select(Location)).all()}
            events_by_item: dict[str, list[dict[str, Any]]] = {}
            for event in db.scalars(
                select(InspectionEvent).order_by(InspectionEvent.created_at.asc(), InspectionEvent.id.asc())
            ).all():
                events_by_item.setdefault(event.item_id, []).append(_event_dict(event))
            items = [_item_dict(row, locations.get(row.location_id or "")) for row in rows]
            for item in items:
                events = list(reversed(events_by_item.get(item["id"], [])))
                item["events"] = events
                item["last_event"] = events[0] if events else None
        needle = query.strip().lower()
        if needle:
            items = [
                item
                for item in items
                if needle
                in " ".join(
                    str(item.get(k, "")) for k in ("id", "title", "owner", "description", "location_note", "area_name")
                ).lower()
            ]
        return items

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(PunchItem, item_id)
            if row is None:
                return None
            area = db.get(Location, row.location_id) if row.location_id else None
            item = _item_dict(row, area)
            events = db.scalars(
                select(InspectionEvent)
                .where(InspectionEvent.item_id == item_id)
                .order_by(InspectionEvent.created_at.desc(), InspectionEvent.id.desc())
            ).all()
            item["events"] = [_event_dict(event) for event in events]
            item["last_event"] = item["events"][0] if item["events"] else None
            item["media"] = [
                _media_dict(asset)
                for asset in db.scalars(
                    select(MediaAsset).where(MediaAsset.item_id == item_id).order_by(MediaAsset.created_at)
                ).all()
            ]
            return item

    def recent_events(self, limit: int = 6) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(InspectionEvent)
                .order_by(InspectionEvent.created_at.desc(), InspectionEvent.id.desc())
                .limit(limit)
            ).all()
            return [_event_dict(row) for row in rows]

    def list_media(self, item_id: str) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(MediaAsset).where(MediaAsset.item_id == item_id).order_by(MediaAsset.created_at)
            ).all()
            return [_media_dict(row) for row in rows]

    def create_item(self, fields: dict[str, Any], photo: dict[str, Any] | None = None) -> dict[str, Any]:
        from site_walk.domain.walk import next_item_id

        now = business_now()
        with SessionLocal.begin() as db:
            walk = db.scalar(select(Walk).order_by(Walk.created_at))
            if walk is None:
                raise NotFound("巡检项目不存在")
            item_ids = db.scalars(select(PunchItem.id)).all()
            item_id = next_item_id(item_ids)
            row = PunchItem(
                id=item_id,
                walk_id=walk.id,
                location_id=fields.get("location_id"),
                title=fields["title"],
                description=fields["description"],
                category=fields["category"],
                severity=fields["severity"],
                owner=fields["owner"],
                status="open",
                location_note=fields.get("location_note", ""),
                before_photo=photo["file_name"] if photo else "",
                after_photo="",
                revision=1,
                created_at=now,
                updated_at=now,
            )
            db.add(row)
            db.flush()
            if photo:
                db.add(self._media_row(photo, item_id, "before", now))
            walk.revision += 1
            walk.updated_at = now
            item = _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)
        return item

    def record_fix(
        self,
        item_id: str,
        photo: dict[str, Any],
        note: str,
        actor: str,
        expected_revision: int | None,
    ) -> dict[str, Any]:
        from site_walk.domain.walk import fix_item

        now = business_now()
        with SessionLocal.begin() as db:
            row = db.get(PunchItem, item_id)
            if row is None:
                raise NotFound("问题不存在")
            if expected_revision is not None and row.revision != expected_revision:
                raise RevisionConflict("问题已被其他人更新")
            current = _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)
            updated, event = fix_item(current, after_photo=photo["file_name"], note=note, actor=actor, now=now)
            row.status = updated["status"]
            row.after_photo = updated["after_photo"]
            row.revision = updated["revision"]
            row.updated_at = now
            db.add(self._media_row(photo, item_id, "after", now))
            db.add(
                InspectionEvent(
                    item_id=item_id,
                    kind=event["kind"],
                    result=event["result"],
                    note=event["note"],
                    evidence_photo=event["evidence_photo"],
                    inspector=event["inspector"],
                    created_at=now,
                )
            )
            walk = db.scalar(select(Walk).order_by(Walk.created_at))
            if walk is None:
                raise RuntimeError("巡检主记录不存在")
            walk.updated_at = now
            walk.revision += 1
            return _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)

    def record_inspection(
        self,
        item_id: str,
        result: str,
        note: str,
        evidence_photo: dict[str, Any] | None,
        inspector: str,
        expected_revision: int | None,
    ) -> dict[str, Any]:
        from site_walk.domain.walk import inspect_item

        now = business_now()
        with SessionLocal.begin() as db:
            row = db.get(PunchItem, item_id)
            if row is None:
                raise NotFound("问题不存在")
            if expected_revision is not None and row.revision != expected_revision:
                raise RevisionConflict("问题已被其他人更新")
            current = _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)
            updated, event = inspect_item(
                current,
                result=result,
                note=note,
                evidence_photo=evidence_photo["file_name"] if evidence_photo else "",
                inspector=inspector,
                now=now,
            )
            row.status = updated["status"]
            row.revision = updated["revision"]
            row.updated_at = now
            if evidence_photo:
                db.add(self._media_row(evidence_photo, item_id, "inspection", now))
            db.add(
                InspectionEvent(
                    item_id=item_id,
                    kind="inspect",
                    result=event["result"],
                    note=event["note"],
                    evidence_photo=event["evidence_photo"],
                    inspector=event["inspector"],
                    created_at=now,
                )
            )
            walk = db.scalar(select(Walk).order_by(Walk.created_at))
            if walk is None:
                raise RuntimeError("巡检主记录不存在")
            walk.updated_at = now
            walk.revision += 1
            return _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)

    def assign_location(
        self,
        item_id: str,
        location_id: str,
        note: str,
        actor: str,
        expected_revision: int | None,
    ) -> dict[str, Any]:
        from site_walk.domain.walk import assign_location

        now = business_now()
        with SessionLocal.begin() as db:
            row = db.get(PunchItem, item_id)
            if row is None:
                raise NotFound("问题不存在")
            if expected_revision is not None and row.revision != expected_revision:
                raise RevisionConflict("问题已被其他人更新")
            current = _item_dict(row, db.get(Location, row.location_id) if row.location_id else None)
            updated = assign_location(current, location_id=location_id, location_note=note, actor=actor, now=now)
            row.location_id = updated["location_id"]
            row.location_note = updated["location_note"]
            row.revision = updated["revision"]
            row.updated_at = now
            walk = db.scalar(select(Walk).order_by(Walk.created_at))
            if walk is None:
                raise RuntimeError("巡检主记录不存在")
            walk.updated_at = now
            walk.revision += 1
            return _item_dict(row, db.get(Location, updated["location_id"]))

    def save_draft(self, fields: dict[str, Any], note: str, model_label: str) -> dict[str, Any]:
        from uuid import uuid4

        draft_id = uuid4().hex[:12]
        now = business_now()
        with SessionLocal.begin() as db:
            db.add(
                AssistantDraft(
                    id=draft_id, fields=fields, note=note[:600], model_label=model_label[:80], created_at=now
                )
            )
        return {"draft_id": draft_id, "fields": fields, "note": note}

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(AssistantDraft, draft_id)
            if row is None:
                return None
            return {
                "draft_id": row.id,
                "fields": row.fields,
                "note": row.note,
                "model_label": row.model_label,
                "created_at": _aware(row.created_at),
            }

    def save_review(self, walk_id: str, result: dict[str, Any], review_id: str) -> dict[str, Any]:
        now = business_now()
        with SessionLocal.begin() as db:
            if db.get(Walk, walk_id) is None:
                raise NotFound("巡检项目不存在")
            row = WalkReview(
                id=review_id,
                walk_id=walk_id,
                status="ok",
                result=result,
                revision=1,
                created_at=now,
                updated_at=now,
            )
            db.add(row)
            db.flush()
            return _review_dict(row)

    def get_review(self, review_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(WalkReview, review_id)
            return _review_dict(row) if row else None

    def update_review(
        self,
        review_id: str,
        result: dict[str, Any],
        expected_revision: int,
    ) -> dict[str, Any]:
        """只更新复核单，不碰源巡检问题和照片。"""
        now = business_now()
        with SessionLocal.begin() as db:
            row = db.get(WalkReview, review_id)
            if row is None:
                raise NotFound("复核记录不存在")
            if row.revision != expected_revision:
                raise RevisionConflict("复核单已被其他人更新")
            row.result = result
            row.status = "ok"
            row.revision = expected_revision + 1
            row.updated_at = now
            db.flush()
            return _review_dict(row)


store = SqlStore()

__all__ = ["Base", "SqlStore", "RevisionConflict", "NotFound", "engine", "init_db", "business_now", "store"]
