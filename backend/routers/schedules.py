from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from pymongo import ReturnDocument

from backend.database import schedules_collection
from backend.routers.auth import get_current_user, require_module
from backend.audit import record_audit

OFFICE_TIMEZONE = timezone(timedelta(hours=7))

router = APIRouter(
    prefix="/api/v1/schedules",
    tags=["Work Schedule"],
    dependencies=[Depends(require_module("schedules"))],
)


class ScheduleCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    start_time: datetime
    end_time: datetime
    location: Optional[str] = Field(default="Văn phòng", max_length=200)
    scope: Literal["personal", "department", "company"] = "personal"
    department: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def utc_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=OFFICE_TIMEZONE)
        return value.astimezone(timezone.utc)

    @field_validator("title", mode="before")
    @classmethod
    def trim_title(cls, value):
        return value.strip() if isinstance(value, str) else value


class ScheduleUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    location: Optional[str] = Field(default=None, max_length=200)
    scope: Optional[Literal["personal", "department", "company"]] = None
    department: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def utc_update_time(cls, value):
        if value is None:
            return value
        if value.tzinfo is None:
            value = value.replace(tzinfo=OFFICE_TIMEZONE)
        return value.astimezone(timezone.utc)


def _stored_time(value: datetime | str) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _serialize_schedule(item: dict) -> dict:
    return {
        "id": str(item["_id"]),
        "title": item["title"],
        "description": item.get("description", ""),
        "start_time": _stored_time(item["start_time"]),
        "end_time": _stored_time(item["end_time"]),
        "location": item.get("location", ""),
        "scope": item.get("scope", "personal"),
        "department": item.get("department"),
        "owner_id": item["owner_id"],
        "owner_name": item.get("owner_name", ""),
    }


@router.get("/")
def list_schedules(
    scope: Literal["personal", "department", "company"] | None = None,
    search: str | None = None,
    page: int = 1,
    limit: int = 100,
    current_user: dict = Depends(get_current_user),
):
    if scope:
        # When filtering by scope, still respect visibility rules
        if scope == "personal":
            visibility_filter = {"scope": "personal", "owner_id": current_user["id"]}
        elif scope == "department":
            visibility_filter = {"scope": "department", "department": current_user.get("department")}
        else:
            visibility_filter = {"scope": scope}
    else:
        visibility_filter = {
            "$or": [
                {"scope": "company"},
                {"scope": "department", "department": current_user.get("department")},
                {"owner_id": current_user["id"]},
            ]
        }

    if search:
        import re
        pattern = re.escape(search.strip())
        visibility_filter = {
            "$and": [
                visibility_filter,
                {"$or": [
                    {"title": {"$regex": pattern, "$options": "i"}},
                    {"description": {"$regex": pattern, "$options": "i"}},
                    {"location": {"$regex": pattern, "$options": "i"}},
                ]},
            ]
        }
    page = max(page, 1)
    limit = min(max(limit, 1), 100)
    items = list(schedules_collection.find(visibility_filter).sort("start_time", 1).skip((page - 1) * limit).limit(limit))
    return [_serialize_schedule(i) for i in items]


@router.post("/")
def create_schedule(payload: ScheduleCreate, current_user: dict = Depends(get_current_user)):
    if payload.end_time <= payload.start_time:
        raise HTTPException(status_code=422, detail="Thời gian kết thúc phải sau thời gian bắt đầu.")
    if payload.scope != "personal" and current_user.get("role") not in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên hoặc quản lý được tạo lịch toàn đơn vị.")

    doc = {
        "title": payload.title.strip(),
        "description": (payload.description or "").strip(),
        "start_time": payload.start_time,
        "end_time": payload.end_time,
        "location": (payload.location or "Văn phòng").strip(),
        "scope": payload.scope,
        "department": payload.department or current_user.get("department"),
        "owner_id": current_user["id"],
        "owner_name": current_user.get("full_name", "Người dùng"),
        "created_at": datetime.now(timezone.utc),
    }
    res = schedules_collection.insert_one(doc)
    doc["_id"] = res.inserted_id
    record_audit(current_user, "create", "schedule", str(res.inserted_id), detail=doc["title"])
    return _serialize_schedule(doc)


@router.patch("/{schedule_id}")
def update_schedule(schedule_id: str, payload: ScheduleUpdate, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(schedule_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch làm việc.")
    item = schedules_collection.find_one({"_id": ObjectId(schedule_id)})
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch làm việc.")
    if item["owner_id"] != current_user["id"] and current_user.get("role") not in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Bạn không có quyền sửa lịch này.")

    updates = payload.model_dump(exclude_none=True)
    if "title" in updates:
        updates["title"] = updates["title"].strip()
        if not updates["title"]:
            raise HTTPException(status_code=422, detail="Tiêu đề lịch không được để trống.")
    start = updates.get("start_time", item["start_time"])
    end = updates.get("end_time", item["end_time"])
    if isinstance(start, str):
        start = datetime.fromisoformat(start)
    if isinstance(end, str):
        end = datetime.fromisoformat(end)
    if end <= start:
        raise HTTPException(status_code=422, detail="Thời gian kết thúc phải sau thời gian bắt đầu.")
    scope = updates.get("scope", item.get("scope", "personal"))
    if scope != "personal" and current_user.get("role") not in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên hoặc quản lý được sửa lịch toàn đơn vị.")

    updated = schedules_collection.find_one_and_update(
        {"_id": ObjectId(schedule_id)},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    record_audit(current_user, "update", "schedule", schedule_id, changes=updates)
    return _serialize_schedule(updated)


@router.delete("/{schedule_id}")
def delete_schedule(schedule_id: str, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(schedule_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch làm việc.")
    item = schedules_collection.find_one({"_id": ObjectId(schedule_id)})
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch làm việc.")
    if item["owner_id"] != current_user["id"] and current_user.get("role") not in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Bạn không có quyền xóa lịch này.")
    schedules_collection.delete_one({"_id": ObjectId(schedule_id)})
    record_audit(current_user, "delete", "schedule", schedule_id, detail=item["title"])
    return {"message": "Đã xóa lịch làm việc."}
