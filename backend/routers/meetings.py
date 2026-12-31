import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from bson import ObjectId
from docx import Document
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from ai_assistant.summarizer import SummarizationError, summarize_text
from backend import google_workspace
from backend.mongo_db import MongoMeetingError, get_meetings_collection
from backend.routers.auth import get_current_user, require_module
from backend.database import tasks_collection, users_collection
from backend.audit import record_audit

router = APIRouter(
    prefix="/api/v1/meetings",
    tags=["Smart Meeting Room"],
    dependencies=[Depends(require_module("meetings"))],
)
LOCAL_MEETINGS: list[dict] = []
logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parents[2]
GOOGLE_CLIENT_SECRETS = BASE_DIR / "credentials.json"
GOOGLE_TOKEN_DIR = BASE_DIR / "google_tokens"
GOOGLE_CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
MEETING_TIMEZONE = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
_oauth_lock = threading.Lock()
_oauth_statuses: dict[str, str] = {}
_oauth_authorization_urls: dict[str, str] = {}


class GoogleMeetError(Exception):
    """Raised when Google Calendar or Meet cannot be used."""


class MeetingCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    participants: list[str] = Field(default_factory=list, max_length=100)
    meeting_date: date
    raw_notes: str = Field(min_length=1, max_length=50000)


class GoogleMeetCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start_at: datetime
    duration_minutes: int = Field(default=60, ge=15, le=480)


class MeetingUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    participants: list[str] | None = Field(default=None, max_length=100)
    meeting_date: date | None = None
    raw_notes: str | None = Field(default=None, min_length=1, max_length=50000)


class MeetingActionTaskRequest(BaseModel):
    action_item_index: int = Field(ge=0)
    assignee_id: str
    deadline: datetime | None = None


def _google_token_file(user_id: str) -> Path:
    return GOOGLE_TOKEN_DIR / f"{user_id}.json"


def _read_google_credentials(user_id: str):
    token_file = _google_token_file(user_id)
    if not token_file.is_file():
        return None
    try:
        from google.oauth2.credentials import Credentials

        return Credentials.from_authorized_user_file(
            str(token_file),
            GOOGLE_CALENDAR_SCOPES,
        )
    except Exception as exc:
        raise GoogleMeetError("Không đọc được token Google Calendar đã lưu.") from exc


def _get_google_calendar_service(user_id: str):
    if _workspace_email(user_id):
        try:
            return google_workspace.get_service(user_id, "calendar", "v3")
        except google_workspace.GoogleWorkspaceError as exc:
            raise GoogleMeetError(str(exc)) from exc

    credentials = _read_google_credentials(user_id)
    if credentials is None:
        raise GoogleMeetError("Bạn chưa kết nối tài khoản Google Calendar.")
    if credentials.expired and credentials.refresh_token:
        try:
            from google.auth.transport.requests import Request

            credentials.refresh(Request())
            token_file = _google_token_file(user_id)
            temporary_token = token_file.with_suffix(".tmp")
            temporary_token.write_text(credentials.to_json(), encoding="utf-8")
            temporary_token.replace(token_file)
        except Exception as exc:
            raise GoogleMeetError("Không làm mới được quyền truy cập Google Calendar.") from exc
    if not credentials.valid:
        raise GoogleMeetError("Quyền Google Calendar đã hết hạn. Hãy kết nối lại tài khoản.")

    try:
        from googleapiclient.discovery import build

        return build("calendar", "v3", credentials=credentials, cache_discovery=False)
    except Exception as exc:
        raise GoogleMeetError("Không khởi tạo được Google Calendar API.") from exc


def _run_google_oauth(user_id: str, ready: threading.Event, result: dict):
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        class BrowserAuthorizationFlow(InstalledAppFlow):
            def authorization_url(self, **kwargs):
                authorization_url, state = super().authorization_url(**kwargs)
                result["authorization_url"] = authorization_url
                ready.set()
                return authorization_url, state

        flow = BrowserAuthorizationFlow.from_client_secrets_file(
            str(GOOGLE_CLIENT_SECRETS), scopes=GOOGLE_CALENDAR_SCOPES
        )
        app_url = os.getenv("APP_URL", "http://127.0.0.1:8000").rstrip("/")
        credentials = flow.run_local_server(
            host="localhost",
            port=0,
            open_browser=False,
            authorization_prompt_message=None,
            success_message=(
                "Kết nối Google Calendar thành công. "
                f'<a href="{app_url}/dashboard?module=meetings">'
                "Quay lại NexusOffice</a>"
            ),
            access_type="offline",
            prompt="consent",
            timeout_seconds=600,
        )
        GOOGLE_TOKEN_DIR.mkdir(parents=True, exist_ok=True)
        token_file = _google_token_file(user_id)
        temporary_token = token_file.with_suffix(".tmp")
        temporary_token.write_text(credentials.to_json(), encoding="utf-8")
        temporary_token.replace(token_file)
        with _oauth_lock:
            _oauth_statuses[user_id] = "connected"
            _oauth_authorization_urls.pop(user_id, None)
    except Exception:
        logger.exception("Google Calendar authorization failed.")
        with _oauth_lock:
            _oauth_statuses[user_id] = "error"
            _oauth_authorization_urls.pop(user_id, None)
        result["error"] = True
        ready.set()


def _start_google_oauth(user_id: str) -> str:
    ready = threading.Event()
    result: dict[str, str | bool] = {}
    thread = threading.Thread(
        target=_run_google_oauth,
        args=(user_id, ready, result),
        daemon=True,
    )
    thread.start()
    if not ready.wait(timeout=15):
        raise GoogleMeetError("Không khởi tạo được cửa sổ xác thực Google. Vui lòng thử lại.")
    if result.get("error"):
        raise GoogleMeetError("Không khởi tạo được OAuth Google. Kiểm tra credentials.json.")
    authorization_url = result.get("authorization_url")
    if not isinstance(authorization_url, str):
        raise GoogleMeetError("Google không trả về liên kết cấp quyền.")
    return authorization_url


def _google_connection_status(user_id: str) -> dict[str, str | bool]:
    try:
        credentials = _read_google_credentials(user_id)
    except GoogleMeetError:
        return {
            "status": "error",
            "credentials_configured": GOOGLE_CLIENT_SECRETS.is_file(),
        }
    if credentials is not None and (credentials.valid or credentials.refresh_token):
        with _oauth_lock:
            _oauth_statuses[user_id] = "connected"
        return {
            "status": "connected",
            "credentials_configured": GOOGLE_CLIENT_SECRETS.is_file(),
        }

    with _oauth_lock:
        current_status = _oauth_statuses.get(user_id, "disconnected")
    return {
        "status": current_status,
        "credentials_configured": GOOGLE_CLIENT_SECRETS.is_file(),
    }


def _get_meetings_col():
    try:
        return get_meetings_collection()
    except MongoMeetingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _workspace_email(user_id: str) -> str | None:
    try:
        client = google_workspace.load_client(user_id=user_id)
    except google_workspace.GoogleWorkspaceError:
        return None
    return google_workspace.connected_email(user_id, client)


@router.post("/generate-minutes")
def create_and_summarize_meeting(
    req: MeetingCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    if not req.title.strip() or not req.raw_notes.strip():
        raise HTTPException(status_code=422, detail="Vui lòng nhập chủ đề và nội dung cuộc họp.")

    try:
        summary = summarize_text(req.raw_notes)
    except SummarizationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    action_keywords = [
        "cần", "phải", "giao", "hoàn thành", "trước ngày",
        "phụ trách", "triển khai", "kiểm tra",
    ]
    lines = [line.strip("-• ") for line in req.raw_notes.splitlines() if line.strip()]
    action_items = [
        line for line in lines
        if any(keyword in line.lower() for keyword in action_keywords)
    ] or ["Rà soát lại nội dung đã thống nhất trong cuộc họp."]

    clean_title = "".join(
        char if char.isalnum() or char in (" ", "_") else "" for char in req.title
    ).strip().replace(" ", "_")
    meeting_record = {
        "title": req.title.strip(),
        "standard_filename": (
            f"BienBan_{clean_title[:50] or 'cuoc_hop'}_{req.meeting_date.isoformat()}.docx"
        ),
        "meeting_date": req.meeting_date.isoformat(),
        "participants": [
            participant.strip()
            for participant in req.participants
            if participant.strip()
        ],
        "raw_notes": req.raw_notes.strip(),
        "ai_summary": summary,
        "action_items": action_items,
        "created_at": datetime.now(timezone.utc),
    }

    collection = _get_meetings_col()
    if collection is not None:
        try:
            result = collection.insert_one(meeting_record)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Không thể lưu biên bản cuộc họp.",
            ) from exc
        meeting_record["id"] = str(result.inserted_id)
        meeting_record.pop("_id", None)
    else:
        meeting_record["id"] = str(len(LOCAL_MEETINGS) + 1)
        LOCAL_MEETINGS.insert(0, meeting_record)
        del LOCAL_MEETINGS[1000:]
        meeting_record["storage_warning"] = (
            "MongoDB chưa được cấu hình; biên bản chỉ được lưu tạm trong tiến trình hiện tại."
        )

    record_audit(current_user, "create", "meeting", meeting_record["id"], detail=meeting_record["title"])
    meeting_record["created_at"] = meeting_record["created_at"].isoformat()
    return meeting_record


@router.patch("/{meeting_id}")
def update_meeting(meeting_id: str, req: MeetingUpdateRequest, current_user: dict = Depends(get_current_user)):
    updates = req.model_dump(exclude_none=True)
    if "title" in updates:
        updates["title"] = updates["title"].strip()
    if "raw_notes" in updates:
        updates["raw_notes"] = updates["raw_notes"].strip()
    if "meeting_date" in updates:
        updates["meeting_date"] = updates["meeting_date"].isoformat()
    if "participants" in updates:
        updates["participants"] = [item.strip() for item in updates["participants"] if item.strip()]
    if not updates:
        raise HTTPException(status_code=400, detail="Không có dữ liệu cập nhật.")
    collection = _get_meetings_col()
    if collection is not None and ObjectId.is_valid(meeting_id):
        updated = collection.find_one_and_update(
            {"_id": ObjectId(meeting_id)},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")
        updated["id"] = str(updated.pop("_id"))
        if isinstance(updated.get("created_at"), datetime):
            updated["created_at"] = updated["created_at"].isoformat()
    else:
        updated = next((item for item in LOCAL_MEETINGS if item["id"] == meeting_id), None)
        if updated is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")
        updated.update(updates)
    record_audit(current_user, "update", "meeting", meeting_id, changes=updates)
    return updated


@router.delete("/{meeting_id}")
def delete_meeting(meeting_id: str, current_user: dict = Depends(get_current_user)):
    collection = _get_meetings_col()
    if collection is not None and ObjectId.is_valid(meeting_id):
        deleted = collection.find_one_and_delete({"_id": ObjectId(meeting_id)})
        if deleted is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")
    else:
        deleted = next((item for item in LOCAL_MEETINGS if item["id"] == meeting_id), None)
        if deleted is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")
        LOCAL_MEETINGS.remove(deleted)
    record_audit(current_user, "delete", "meeting", meeting_id, detail=deleted.get("title"))
    return {"message": "Đã xóa biên bản họp."}


@router.post("/{meeting_id}/action-items/tasks")
def create_task_from_action_item(
    meeting_id: str,
    req: MeetingActionTaskRequest,
    current_user: dict = Depends(get_current_user),
):
    collection = _get_meetings_col()
    meeting = collection.find_one({"_id": ObjectId(meeting_id)}) if collection is not None and ObjectId.is_valid(meeting_id) else None
    if meeting is None:
        meeting = next((item for item in LOCAL_MEETINGS if item["id"] == meeting_id), None)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")
    action_items = meeting.get("action_items") or []
    if req.action_item_index >= len(action_items):
        raise HTTPException(status_code=422, detail="Không tìm thấy đầu việc trong biên bản.")
    if not ObjectId.is_valid(req.assignee_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên được giao việc.")
    assignee = users_collection.find_one({"_id": ObjectId(req.assignee_id)})
    if assignee is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên được giao việc.")

    action_item = action_items[req.action_item_index]
    task = {
        "title": action_item[:200],
        "description": f"Tạo từ đầu việc của biên bản: {meeting.get('title', '')}",
        "priority": "medium",
        "deadline": req.deadline,
        "creator_id": current_user["id"],
        "assignee_id": req.assignee_id,
        "status": "todo",
        "meeting_id": meeting_id,
        "action_item_index": req.action_item_index,
        "created_at": datetime.now(timezone.utc),
    }
    result = tasks_collection.insert_one(task)
    record_audit(current_user, "create", "task", str(result.inserted_id), detail=action_item)
    return {"id": str(result.inserted_id), "title": task["title"], "assignee_id": req.assignee_id}


@router.get("/")
def list_meetings(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: int = 1,
    search: str | None = None,
):
    page = max(page, 1)
    collection = _get_meetings_col()
    if collection is not None:
        try:
            query = {}
            if search:
                import re
                pattern = re.escape(search.strip())
                query = {
                    "$or": [
                        {"title": {"$regex": pattern, "$options": "i"}},
                        {"raw_notes": {"$regex": pattern, "$options": "i"}},
                        {"participants": {"$regex": pattern, "$options": "i"}},
                    ]
                }
            cursor = collection.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
            items = []
            for doc in cursor:
                doc["id"] = str(doc.pop("_id"))
                if isinstance(doc.get("created_at"), datetime):
                    doc["created_at"] = doc["created_at"].isoformat()
                items.append(doc)
            return {"items": items}
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Không thể tải lịch sử cuộc họp.",
            ) from exc
    return {
        "items": LOCAL_MEETINGS[:limit],
        "storage_warning": "Lịch sử chỉ được lưu tạm trong tiến trình hiện tại.",
    }


@router.get("/google/status")
def google_calendar_status(current_user: dict = Depends(get_current_user)):
    email = _workspace_email(current_user["id"])
    if email:
        return {"status": "connected", "credentials_configured": True, "email": email}
    return _google_connection_status(current_user["id"])


@router.get("/{meeting_id}/docx")
def download_minutes(meeting_id: str):
    collection = _get_meetings_col()
    if collection is None:
        meeting = next((record for record in LOCAL_MEETINGS if record["id"] == meeting_id), None)
    elif ObjectId.is_valid(meeting_id):
        meeting = collection.find_one({"_id": ObjectId(meeting_id)})
    else:
        meeting = None
    if meeting is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy biên bản.")

    document = Document()
    document.add_heading(meeting["title"], 0)
    document.add_paragraph(f"Ngày họp: {meeting.get('meeting_date', '')}")
    if participants := meeting.get("participants"):
        document.add_paragraph("Thành phần: " + ", ".join(participants))
    document.add_heading("Tóm tắt", level=1)
    document.add_paragraph(meeting.get("ai_summary") or "")
    document.add_heading("Đầu việc", level=1)
    for action in meeting.get("action_items", []):
        document.add_paragraph(action, style="List Bullet")
    document.add_heading("Ghi chú cuộc họp", level=1)
    document.add_paragraph(meeting.get("raw_notes") or "")
    content = BytesIO()
    document.save(content)
    filename = quote(meeting.get("standard_filename") or "BienBan.docx", safe="")
    return Response(
        content.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "Cache-Control": "private, no-store"},
    )


@router.post("/google/connect")
def connect_google_calendar(current_user: dict = Depends(get_current_user)):
    if not GOOGLE_CLIENT_SECRETS.is_file():
        raise HTTPException(
            status_code=503,
            detail="Không tìm thấy credentials.json trong thư mục dự án.",
        )
    user_id = current_user["id"]
    connection_status = _google_connection_status(user_id)["status"]
    with _oauth_lock:
        if _oauth_statuses.get(user_id) == "connecting":
            return {
                "status": "connecting",
                "authorization_url": _oauth_authorization_urls.get(user_id),
            }
        if connection_status == "connected":
            return {"status": "connected"}
        _oauth_statuses[user_id] = "connecting"
    try:
        authorization_url = _start_google_oauth(user_id)
    except GoogleMeetError as exc:
        with _oauth_lock:
            _oauth_statuses[user_id] = "error"
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    with _oauth_lock:
        _oauth_authorization_urls[user_id] = authorization_url
    return {
        "status": "connecting",
        "authorization_url": authorization_url,
        "message": "Đã mở trang Google trong cửa sổ mới để cấp quyền Calendar.",
    }


def _meeting_link(event: dict) -> str | None:
    if event.get("hangoutLink"):
        return event["hangoutLink"]
    for entry_point in event.get("conferenceData", {}).get("entryPoints", []):
        if entry_point.get("entryPointType") == "video" and entry_point.get("uri"):
            return entry_point["uri"]
    return None


@router.post("/google/create")
def create_google_meet(
    req: GoogleMeetCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    if not current_user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")
    title = req.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Vui lòng nhập chủ đề cuộc họp.")

    start_at = req.start_at
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=MEETING_TIMEZONE)
    else:
        start_at = start_at.astimezone(MEETING_TIMEZONE)
    if start_at <= datetime.now(MEETING_TIMEZONE):
        raise HTTPException(status_code=422, detail="Thời gian họp phải ở tương lai.")

    end_at = start_at + timedelta(minutes=req.duration_minutes)
    event_body = {
        "summary": title,
        "start": {
            "dateTime": start_at.isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
        },
        "end": {
            "dateTime": end_at.isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
        },
        "conferenceData": {
            "createRequest": {
                "requestId": uuid4().hex,
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            },
        },
    }

    try:
        service = _get_google_calendar_service(current_user["id"])
    except GoogleMeetError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        event = service.events().insert(
            calendarId="primary",
            body=event_body,
            conferenceDataVersion=1,
        ).execute()
    except Exception as exc:
        logger.exception("Google Calendar event creation failed.")
        raise HTTPException(
            status_code=502,
            detail="Google Calendar không tạo được sự kiện. Hãy kiểm tra kết nối và quyền Calendar.",
        ) from exc

    event_id = event.get("id")
    calendar_url = event.get("htmlLink")
    meet_url = _meeting_link(event)
    if not meet_url and event_id:
        for _ in range(5):
            time.sleep(1)
            try:
                latest = service.events().get(calendarId="primary", eventId=event_id).execute()
            except Exception as exc:
                logger.warning("Could not read Meet link after creating Calendar event (%s).", type(exc).__name__)
                break
            calendar_url = latest.get("htmlLink") or calendar_url
            meet_url = _meeting_link(latest)
            if meet_url:
                break

    return {
        "status": "created" if meet_url else "conference_pending",
        "title": title,
        "start_at": start_at.isoformat(),
        "end_at": end_at.isoformat(),
        "meet_url": meet_url,
        "calendar_url": calendar_url,
        "event_id": event_id,
        "message": (
            "Đã tạo sự kiện và link Google Meet."
            if meet_url
            else "Sự kiện đã tạo; link Meet đang được Google chuẩn bị. Hãy mở sự kiện trên Google Calendar."
        ),
    }
