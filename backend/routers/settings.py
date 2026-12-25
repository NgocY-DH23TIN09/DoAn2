from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.database import audit_logs_collection, settings_collection, users_collection
from backend.permissions import ACTIONS, DEFAULT_PERMISSIONS, MODULES, system_config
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
    permissions["manager"] = list(MODULES)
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


@router.get("/permissions/users", dependencies=[Depends(require_roles("admin", "manager"))])
def list_user_permissions():
    users = []
    for user in users_collection.find({}, {"password_hash": 0}).sort("full_name", 1):
        users.append({
            "id": str(user["_id"]),
            "full_name": user.get("full_name", ""),
            "email": user.get("email", ""),
            "role": user.get("role", "employee"),
            "permissions": user.get("permissions"),
        })
    return users


@router.put("/permissions/users/{user_id}", dependencies=[Depends(require_roles("admin", "manager"))])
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
    if target.get("role") in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Chỉ phân quyền cho tài khoản nhân viên.")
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
