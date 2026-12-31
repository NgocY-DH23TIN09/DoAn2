from datetime import datetime, time, timezone
import os
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from backend.database import audit_logs_collection, documents_collection, settings_collection, users_collection
from backend import document_storage, google_workspace
from ai_assistant.summarizer import get_gemini_api_key
from backend.permissions import ACTIONS, DEFAULT_PERMISSIONS, MODULES, effective_permissions, system_config
from backend.routers.auth import get_current_user, require_roles
from bson import ObjectId

router = APIRouter(
    prefix="/api/v1/settings",
    tags=["Settings & Permissions"],
    dependencies=[Depends(get_current_user)],
)

class SystemSettingsPayload(BaseModel):
    organization_name: str = Field(default="Văn phòng số NexusOffice", max_length=200)
    language: Literal["vi", "en"] = "vi"
    theme: Literal["light", "dark"] = "light"
    ai_auto_summarize: bool = True
    require_two_step_approval: bool = False
    permissions: dict[str, list[str]] | None = None


class UserPermissionsPayload(BaseModel):
    permissions: dict[str, list[str]]


@router.get("/", dependencies=[Depends(require_roles("admin"))])
def get_system_settings():
    config = system_config()
    configured_permissions = config.get("permissions") or {}
    permissions = {}
    for role in ("admin", "manager", "employee"):
        configured = configured_permissions.get(role)
        if isinstance(configured, dict):
            permissions[role] = [
                module for module in MODULES
                if isinstance(configured.get(module), list) and configured[module]
            ]
        elif isinstance(configured, list):
            permissions[role] = [module for module in configured if module in MODULES]
        else:
            permissions[role] = [
                module for module, actions in DEFAULT_PERMISSIONS.get(role, {}).items()
                if actions
            ]
    permissions["admin"] = []
    return {
        **SystemSettingsPayload().model_dump(),
        **config,
        "permissions": permissions,
        "require_two_step_approval": bool(config.get("require_two_step_approval", False)),
        "two_step_approval_supported": True,
    }


@router.put("/", dependencies=[Depends(require_roles("admin"))])
def update_system_settings(payload: SystemSettingsPayload, current_user: dict = Depends(get_current_user)):
    sent_fields = payload.model_fields_set
    data = payload.model_dump(exclude={"permissions"}, include=set(sent_fields))
    if payload.permissions is not None:
        configured = dict(get_system_settings()["permissions"])
        for role, modules in payload.permissions.items():
            if role == "admin" and set(modules) == set(MODULES):
                continue
            if role not in {"manager", "employee"} or not set(modules) <= set(MODULES) - {"settings"}:
                raise HTTPException(status_code=422, detail="Vai trò hoặc phân hệ trong bảng quyền không hợp lệ.")
            configured[role] = list(dict.fromkeys(modules))
        data["permissions"] = configured
    data["updated_by"] = current_user["id"]
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    settings_collection.update_one(
        {"_id": "global_config"},
        {"$set": data},
        upsert=True,
    )
    return {"message": "Đã lưu cấu hình hệ thống & giao diện.", "settings": data}


@router.get("/audit", dependencies=[Depends(require_roles("admin"))])
def list_audit_logs(limit: int = 100, entity_type: str | None = None):
    query = {"entity_type": entity_type} if entity_type else {}
    limit = max(1, min(limit, 500))
    items = []
    for item in audit_logs_collection.find(query).sort("created_at", -1).limit(limit):
        item["id"] = str(item.pop("_id"))
        if hasattr(item.get("created_at"), "isoformat"):
            item["created_at"] = item["created_at"].isoformat()
        items.append(item)
    return items


def _audit_serialize(item: dict, actor_email: str = "") -> dict:
    created_at = item.get("created_at")
    return {
        "id": str(item["_id"]),
        "actor_id": item.get("actor_id", ""),
        "actor_name": item.get("actor_name", ""),
        "actor_email": actor_email,
        "action": item.get("action", ""),
        "entity_type": item.get("entity_type", ""),
        "entity_id": item.get("entity_id", ""),
        "detail": item.get("detail"),
        "changes": jsonable_encoder(item.get("changes") or {}),
        "result": item.get("result") or "unknown",
        "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at or ""),
    }


@router.get("/audit/logs", dependencies=[Depends(require_roles("admin"))])
def list_audit_log_page(
    search: str | None = Query(default=None, max_length=150),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    action: str | None = Query(default=None, max_length=50),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    query: dict = {}
    if search and search.strip():
        term = search.strip()
        escaped = re.escape(term)
        matched_user_ids = [
            str(user["_id"])
            for user in users_collection.find(
                {
                    "$or": [
                        {"full_name": {"$regex": escaped, "$options": "i"}},
                        {"email": {"$regex": escaped, "$options": "i"}},
                    ]
                },
                {"_id": 1},
            )
        ]
        query["$or"] = [
            {"actor_name": {"$regex": escaped, "$options": "i"}},
            {"actor_id": {"$in": matched_user_ids}},
        ]
    if action:
        query["action"] = action
    created_range: dict = {}
    try:
        if date_from:
            created_range["$gte"] = datetime.combine(
                datetime.strptime(date_from, "%Y-%m-%d").date(),
                time.min,
                tzinfo=timezone.utc,
            )
        if date_to:
            created_range["$lte"] = datetime.combine(
                datetime.strptime(date_to, "%Y-%m-%d").date(),
                time.max,
                tzinfo=timezone.utc,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Ngày lọc phải có định dạng YYYY-MM-DD.") from exc
    if created_range:
        query["created_at"] = created_range

    total = audit_logs_collection.count_documents(query)
    items = []
    for item in (
        audit_logs_collection.find(query)
        .sort("created_at", -1)
        .skip((page - 1) * page_size)
        .limit(page_size)
    ):
        actor_email = ""
        actor_id = item.get("actor_id", "")
        if ObjectId.is_valid(actor_id):
            actor = users_collection.find_one(
                {"_id": ObjectId(actor_id)},
                {"email": 1},
            )
            actor_email = actor.get("email", "") if actor else ""
        items.append(_audit_serialize(item, actor_email))
    actions = sorted(
        action for action in audit_logs_collection.distinct("action") if isinstance(action, str) and action
    )
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
        "action_types": actions,
    }


@router.get("/audit/logs/{audit_id}", dependencies=[Depends(require_roles("admin"))])
def get_audit_log_detail(audit_id: str):
    if not ObjectId.is_valid(audit_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy nhật ký.")
    item = audit_logs_collection.find_one({"_id": ObjectId(audit_id)})
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhật ký.")
    actor_email = ""
    actor_id = item.get("actor_id", "")
    if ObjectId.is_valid(actor_id):
        actor = users_collection.find_one({"_id": ObjectId(actor_id)}, {"email": 1})
        actor_email = actor.get("email", "") if actor else ""
    return _audit_serialize(item, actor_email)


@router.get("/storage-overview", dependencies=[Depends(require_roles("admin"))])
def storage_overview(request: Request, current_user: dict = Depends(get_current_user)):
    origin = f"{request.url.scheme}://{request.url.netloc}"
    google_configured = False
    google_connected = False
    google_email = None
    google_message = "Chưa cấu hình Google OAuth."
    try:
        client = google_workspace.load_client(origin, current_user["id"])
        google_configured = True
        google_email = google_workspace.connected_email(current_user["id"], client)
        google_connected = bool(google_email)
        google_message = (
            f"Google Drive đang kết nối với {google_email}."
            if google_email else "Google OAuth đã cấu hình nhưng chưa kết nối tài khoản."
        )
    except google_workspace.GoogleWorkspaceError as exc:
        google_message = str(exc)

    storage = document_storage.library_status(current_user)
    binding = settings_collection.find_one({"_id": document_storage.LIBRARY_ID})
    can_sync = bool(
        storage.get("ready")
        and binding
        and binding.get("owner_user_id") == current_user["id"]
    )
    gemini_key = get_gemini_api_key()
    gemini_configured = bool(gemini_key)
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_username = os.getenv("SMTP_USERNAME", "").strip()
    return {
        "google_drive": {
            "configured": google_configured,
            "connected": google_connected,
            "email": google_email,
            "message": google_message,
        },
        "storage": {
            "ready": bool(storage.get("ready")),
            "can_activate": bool(storage.get("can_activate")),
            "can_sync": can_sync,
            "reconnect_required": bool(storage.get("reconnect_required")),
            "inventory_error": storage.get("inventory_error"),
            "message": storage.get("message"),
            "folder_url": storage.get("folder_url"),
            "drive_file_count": storage.get("drive_file_count"),
            "drive_folder_count": storage.get("drive_folder_count"),
        },
        "documents": {
            "total": documents_collection.count_documents({}),
        },
        "gemini": {
            "configured": gemini_configured,
            "model": os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite",
        },
        "smtp": {
            "configured": bool(smtp_host),
            "username_configured": bool(smtp_username),
            "tls": os.getenv("SMTP_TLS", "true").lower() == "true",
        },
    }


@router.get("/permissions/users", dependencies=[Depends(require_roles("admin"))])
def list_user_permissions():
    users = []
    for user in users_collection.find({}, {"password_hash": 0}).sort("full_name", 1):
        users.append({
            "id": str(user["_id"]),
            "full_name": user.get("full_name", ""),
            "email": user.get("email", ""),
            "role": user.get("role", "employee"),
            "department": user.get("department") or "Chưa phân phòng",
            "permissions": effective_permissions(user),
        })
    return users


@router.put("/permissions/users/{user_id}", dependencies=[Depends(require_roles("admin"))])
def update_user_permissions(
    user_id: str,
    payload: UserPermissionsPayload,
    current_user: dict = Depends(get_current_user),
):
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=422, detail="Mã tài khoản không hợp lệ.")
    target = users_collection.find_one({"_id": ObjectId(user_id)})
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")
    if target.get("role") == "admin":
        raise HTTPException(status_code=403, detail="Không thể thay đổi quyền nghiệp vụ của tài khoản Admin.")

    permissions = {}
    for module, actions in payload.permissions.items():
        if module not in MODULES:
            raise HTTPException(status_code=422, detail=f"Chức năng không hợp lệ: {module}")
        unknown = set(actions) - set(ACTIONS)
        if unknown:
            raise HTTPException(status_code=422, detail="Loại quyền không hợp lệ.")
        permissions[module] = list(dict.fromkeys(actions))

    users_collection.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"permissions": permissions, "permissions_updated_at": datetime.now(timezone.utc)}},
    )
    return {"message": "Đã cập nhật quyền tài khoản.", "permissions": permissions}
