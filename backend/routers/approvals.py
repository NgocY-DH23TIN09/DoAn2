from datetime import datetime, timezone
from typing import Literal, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.database import approvals_collection, users_collection
from backend.routers.auth import get_current_user, require_action, require_module
from backend.permissions import system_config
from backend.audit import record_audit

router = APIRouter(
    prefix="/api/v1/approvals",
    tags=["E-Office Approvals"],
    dependencies=[Depends(require_module("approvals"))],
)


class ApprovalCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=2, max_length=200)
    request_type: Literal["leave", "expense", "document", "procurement"] = "document"
    content: str = Field(min_length=5, max_length=10000)
    amount: Optional[float] = Field(default=0, ge=0)
    approver_id: str | None = None
    approver_ids: list[str] = Field(default_factory=list, max_length=2)


class ApprovalDecision(BaseModel):
    action: Literal["approved", "rejected"]
    comment: Optional[str] = Field(default="", max_length=1000)


@router.get("/approvers")
def list_approvers():
    return [
        {"id": str(user["_id"]), "name": user.get("full_name") or user.get("username", "")}
        for user in users_collection.find({"is_active": {"$ne": False}}, {"full_name": 1, "username": 1})
        .sort("full_name", 1).limit(200)
    ]


@router.get("/")
def list_approvals(
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    limit: int = 100,
    current_user: dict = Depends(require_action("approvals", "view")),
):
    query: dict = {}
    if current_user.get("role") == "employee":
        query["$or"] = [
            {"requester_id": current_user["id"]},
            {"approver_id": current_user["id"]},
            {"approver_ids": current_user["id"]},
        ]
    if status:
        query["status"] = status
    if search:
        import re
        pattern = re.escape(search.strip())
        search_query = {
            "$or": [
                {"title": {"$regex": pattern, "$options": "i"}},
                {"code": {"$regex": pattern, "$options": "i"}},
                {"content": {"$regex": pattern, "$options": "i"}},
            ]
        }
        query = {"$and": [query, search_query]} if query else search_query

    page = max(page, 1)
    limit = min(max(limit, 1), 100)
    items = list(approvals_collection.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit))
    return [
        {
            "id": str(a["_id"]),
            "code": a["code"],
            "title": a["title"],
            "request_type": a["request_type"],
            "content": a["content"],
            "amount": a.get("amount", 0),
            "requester_name": a["requester_name"],
            "approver_id": a["approver_id"],
            "approver_name": a["approver_name"],
            "approver_ids": a.get("approver_ids", [a["approver_id"]]),
            "approver_names": a.get("approver_names", [a["approver_name"]]),
            "approval_stage": a.get("approval_stage", 1),
            "status": a["status"],
            "history": a.get("history", []),
            "created_at": a["created_at"].isoformat(),
        }
        for a in items
    ]


@router.post("/")
def submit_approval(payload: ApprovalCreate, current_user: dict = Depends(require_action("approvals", "add"))):
    ids = list(dict.fromkeys(payload.approver_ids or ([payload.approver_id] if payload.approver_id else [])))
    if not ids:
        raise HTTPException(status_code=422, detail="Vui lòng chọn người phê duyệt.")
    two_step = system_config().get("require_two_step_approval", False)
    if two_step and len(ids) != 2:
        raise HTTPException(status_code=422, detail="Cấu hình hai cấp yêu cầu đủ người duyệt cấp 1 và cấp 2.")
    if not two_step:
        ids = ids[:1]
    approvers = []
    for approver_id in ids:
        if not ObjectId.is_valid(approver_id):
            raise HTTPException(status_code=404, detail="Người phê duyệt không hợp lệ.")
        approver = users_collection.find_one({"_id": ObjectId(approver_id)})
        if not approver or not approver.get("is_active", True):
            raise HTTPException(status_code=404, detail="Không tìm thấy người phê duyệt.")
        approvers.append(approver)

    now = datetime.now(timezone.utc)
    approval_id = ObjectId()
    code = f"TK-{now:%Y%m%d}-{approval_id}"
    doc = {
        "_id": approval_id,
        "code": code,
        "title": payload.title.strip(),
        "request_type": payload.request_type,
        "content": payload.content.strip(),
        "amount": payload.amount or 0,
        "requester_id": current_user["id"],
        "requester_name": current_user.get("full_name", ""),
        "approver_id": str(approvers[0]["_id"]),
        "approver_name": approvers[0].get("full_name", ""),
        "approver_ids": [str(item["_id"]) for item in approvers],
        "approver_names": [item.get("full_name", "") for item in approvers],
        "approval_stage": 1,
        "status": "pending",
        "history": [
            {
                "actor": current_user.get("full_name", ""),
                "action": "submitted",
                "comment": "Khởi tạo phiếu trình ký",
                "at": now.isoformat(),
            }
        ],
        "created_at": now,
    }
    res = approvals_collection.insert_one(doc)
    record_audit(current_user, "create", "approval", str(res.inserted_id), detail=doc["title"])
    return {"id": str(res.inserted_id), "code": code, "status": "pending"}


@router.post("/{approval_id}/decide")
def decide_approval(
    approval_id: str,
    payload: ApprovalDecision,
    current_user: dict = Depends(require_action("approvals", "edit")),
):
    if not ObjectId.is_valid(approval_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trình ký.")
    now = datetime.now(timezone.utc)
    log_entry = {
        "actor": current_user.get("full_name", ""),
        "action": payload.action,
        "comment": payload.comment or ("Đã ký duyệt điện tử" if payload.action == "approved" else "Từ chối phê duyệt"),
        "at": now.isoformat(),
    }
    item = approvals_collection.find_one({"_id": ObjectId(approval_id)})
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trình ký.")
    if item["status"] != "pending":
        raise HTTPException(status_code=409, detail="Hồ sơ trình ký đã được xử lý.")

    approver_ids = item.get("approver_ids") or [item["approver_id"]]
    stage = item.get("approval_stage", 1)
    if current_user.get("role") != "admin" and approver_ids[min(stage - 1, len(approver_ids) - 1)] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Chưa đến lượt hoặc bạn không được chỉ định ký duyệt hồ sơ này.")
    if payload.action == "rejected":
        result_status = "rejected"
        next_stage = stage
    elif stage < len(approver_ids):
        result_status = "pending"
        next_stage = stage + 1
    else:
        result_status = "approved"
        next_stage = stage

    result = approvals_collection.update_one(
        {"_id": ObjectId(approval_id), "status": "pending", "approval_stage": stage},
        {
            "$set": {"status": result_status, "approval_stage": next_stage, "decided_at": now if result_status != "pending" else None},
            "$push": {"history": log_entry},
        },
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="Hồ sơ trình ký đã được xử lý.")
    record_audit(current_user, payload.action, "approval", approval_id, detail=item["title"])
    return {"id": approval_id, "status": result_status, "approval_stage": next_stage}
