import re
from datetime import datetime, timezone
from typing import Literal, Optional
from uuid import uuid4

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.database import auth_sessions_collection, departments_collection, users_collection
from backend.routers.auth import get_current_user, require_action, require_roles
from backend.security import hash_password
from backend.audit import record_audit

router = APIRouter(
    prefix="/api/v1/employees",
    tags=["Employees & HR"],
    dependencies=[Depends(get_current_user)],
)


class EmployeeCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=5, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=30)
    position: str = Field(default="Nhân viên", max_length=100)
    department: str = Field(default="Phòng Hành chính", max_length=100)
    role: Literal["admin", "manager", "employee"] = "employee"
    password: str = Field(default="Welcome@123", min_length=8)


class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    role: Optional[Literal["admin", "manager", "employee"]] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


def _serialize_user(u: dict) -> dict:
    return {
        "id": str(u["_id"]),
        "username": u.get("username", ""),
        "full_name": u.get("full_name", ""),
        "email": u.get("email", ""),
        "phone": u.get("phone"),
        "position": u.get("position") or "Nhân viên",
        "department": u.get("department") or "Chưa phân phòng",
        "company": u.get("company") or "Văn phòng số",
        "role": u.get("role", "employee"),
        "is_active": u.get("is_active", True),
        "created_at": u.get("created_at").isoformat() if isinstance(u.get("created_at"), datetime) else None,
    }


@router.get("/", dependencies=[Depends(require_action("employees", "view"))])
def list_employees(department: Optional[str] = None, search: Optional[str] = None):
    query: dict = {}
    if department:
        query["department"] = department
    if search:
        search = re.escape(search)
        query["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
            {"position": {"$regex": search, "$options": "i"}},
        ]
    users = list(users_collection.find(query).sort("full_name", 1))
    return [_serialize_user(u) for u in users]


@router.post("/")
def create_employee(payload: EmployeeCreate, actor: dict = Depends(require_action("employees", "add"))):
    if actor["role"] not in {"admin", "manager"} and payload.role != "employee":
        raise HTTPException(status_code=403, detail="Quản lý chỉ có thể tạo tài khoản nhân viên.")
    if actor["role"] == "manager" and payload.role != "employee":
        raise HTTPException(status_code=403, detail="Quản lý chỉ được tạo tài khoản nhân viên.")
    if users_collection.find_one({"email": payload.email.lower().strip()}):
        raise HTTPException(status_code=400, detail="Email nhân viên đã tồn tại.")

    doc = {
        "username": f"emp_{uuid4().hex[:8]}",
        "full_name": payload.full_name.strip(),
        "email": payload.email.lower().strip(),
        "phone": payload.phone.strip() if payload.phone else None,
        "position": payload.position.strip(),
        "department": payload.department.strip(),
        "company": "Văn phòng số",
        "role": payload.role,
        "password_hash": hash_password(payload.password),
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    }
    res = users_collection.insert_one(doc)
    doc["_id"] = res.inserted_id
    record_audit(actor, "create", "employee", str(res.inserted_id), detail=doc["full_name"])
    return _serialize_user(doc)


@router.patch("/{emp_id}", dependencies=[Depends(require_action("employees", "edit"))])
def update_employee(
    emp_id: str,
    payload: EmployeeUpdate,
    actor: dict = Depends(require_action("employees", "edit")),
):
    if not ObjectId.is_valid(emp_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    target = users_collection.find_one({"_id": ObjectId(emp_id)})
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    if actor.get("role") == "employee" and (
        target.get("role") != "employee"
        or payload.role not in {None, "employee"}
    ):
        raise HTTPException(status_code=403, detail="Nhân viên chỉ được sửa tài khoản nhân viên.")
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "password" in updates:
        updates["password_hash"] = hash_password(updates.pop("password"))
        auth_sessions_collection.update_many(
            {"user_id": emp_id},
            {"$set": {"revoked": True}},
        )
    if not updates:
        raise HTTPException(status_code=400, detail="Không có dữ liệu cập nhật.")
    updated = users_collection.find_one_and_update(
        {"_id": ObjectId(emp_id)},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    record_audit(actor, "update", "employee", emp_id, changes={
        key: value for key, value in updates.items() if key != "password_hash"
    })
    return _serialize_user(updated)


@router.delete("/{emp_id}", dependencies=[Depends(require_action("employees", "delete"))])
def delete_employee(
    emp_id: str,
    actor: dict = Depends(require_action("employees", "delete")),
):
    if not ObjectId.is_valid(emp_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    target = users_collection.find_one({"_id": ObjectId(emp_id)})
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    if actor.get("role") == "employee" and target.get("role") != "employee":
        raise HTTPException(status_code=403, detail="Nhân viên chỉ được xóa tài khoản nhân viên.")
    if actor.get("id") == emp_id:
        raise HTTPException(status_code=400, detail="Không thể xóa tài khoản đang đăng nhập.")
    users_collection.delete_one({"_id": ObjectId(emp_id)})
    auth_sessions_collection.delete_many({"user_id": emp_id})
    record_audit(actor, "delete", "employee", emp_id, detail=target.get("full_name", ""))
    return {"message": "Đã xóa tài khoản nhân viên."}


@router.get("/departments", dependencies=[Depends(require_roles("admin"))])
def list_departments():
    depts = list(departments_collection.find().sort("name", 1))
    if not depts:
        default_depts = [
            {"name": "Ban Giám đốc", "description": "Điều hành chiến lược"},
            {"name": "Phòng Công Nghệ Thông Tin", "description": "Hạ tầng & Phát triển phần mềm"},
            {"name": "Phòng Hành chính - Nhân sự", "description": "Quản trị nhân sự & Văn thư"},
            {"name": "Phòng Kinh doanh", "description": "Phát triển thị trường & Khách hàng"},
            {"name": "Phòng Kế toán - Tài chính", "description": "Quản lý ngân sách & Chứng từ"},
        ]
        departments_collection.insert_many(default_depts)
        depts = list(departments_collection.find().sort("name", 1))
    return [{"id": str(d["_id"]), "name": d["name"], "description": d.get("description", "")} for d in depts]


class DepartmentPayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default="", max_length=500)


@router.post("/departments", dependencies=[Depends(require_roles("admin"))])
def create_department(payload: DepartmentPayload, actor: dict = Depends(require_roles("admin"))):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Tên phòng ban không được để trống.")
    if departments_collection.find_one({"name": name}):
        raise HTTPException(status_code=409, detail="Phòng ban đã tồn tại.")
    result = departments_collection.insert_one({"name": name, "description": payload.description or ""})
    record_audit(actor, "create", "department", str(result.inserted_id), detail=name)
    return {"id": str(result.inserted_id), "name": name, "description": payload.description or ""}


@router.patch("/departments/{department_id}", dependencies=[Depends(require_roles("admin"))])
def update_department(
    department_id: str,
    payload: DepartmentPayload,
    actor: dict = Depends(require_roles("admin")),
):
    if not ObjectId.is_valid(department_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Tên phòng ban không được để trống.")
    old = departments_collection.find_one({"_id": ObjectId(department_id)})
    if not old:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")
    duplicate = departments_collection.find_one({"name": name, "_id": {"$ne": ObjectId(department_id)}})
    if duplicate:
        raise HTTPException(status_code=409, detail="Tên phòng ban đã tồn tại.")
    departments_collection.update_one(
        {"_id": ObjectId(department_id)},
        {"$set": {"name": name, "description": payload.description or ""}},
    )
    if old.get("name") != name:
        users_collection.update_many(
            {"department": old["name"]},
            {"$set": {"department": name}},
        )
    record_audit(actor, "update", "department", department_id, changes={"name": name, "description": payload.description or ""})
    return {"id": department_id, "name": name, "description": payload.description or ""}


@router.delete("/departments/{department_id}", dependencies=[Depends(require_roles("admin"))])
def delete_department(department_id: str, actor: dict = Depends(require_roles("admin"))):
    if not ObjectId.is_valid(department_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")
    deleted = departments_collection.find_one({"_id": ObjectId(department_id)})
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")
    employee_count = users_collection.count_documents({"department": deleted["name"]})
    if employee_count:
        raise HTTPException(
            status_code=409,
            detail=f"Phòng ban đang có {employee_count} nhân viên. Hãy chuyển nhân viên sang phòng ban khác trước khi xóa.",
        )
    departments_collection.delete_one({"_id": ObjectId(department_id)})
    record_audit(actor, "delete", "department", department_id, detail=deleted["name"])
    return {"message": "Đã xóa phòng ban."}
