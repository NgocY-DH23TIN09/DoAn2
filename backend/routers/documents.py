import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from ntpath import basename
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4
from zipfile import BadZipFile

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from lxml.etree import XMLSyntaxError
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from pydantic import BaseModel, Field

from ai_assistant.document_analysis import DocumentAnalysis, analyze_document
from ai_assistant.extractor import extract_text_from_file
from ai_assistant.summarizer import summarize_document_text
from backend import document_storage
from backend.database import document_counters_collection, documents_collection
from backend.document_preview import word_preview_blocks
from backend.google_workspace import GoogleWorkspaceError
from backend.permissions import system_config
from backend.routers.auth import get_current_user, require_module, require_roles
from backend.schemas.document import DocumentResponse
from backend.audit import record_audit


_require_documents_module = require_module("documents")


def _require_documents_access(request: Request, current_user: dict = Depends(get_current_user)):
    if current_user.get("role") == "admin" and (
        request.url.path == "/api/v1/documents/storage"
        or (request.method == "DELETE" and request.url.path.startswith("/api/v1/documents/"))
    ):
        return current_user
    return _require_documents_module(current_user)


router = APIRouter(
    tags=["Documents"],
    dependencies=[Depends(_require_documents_access)],
)

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv", ".jpg", ".jpeg", ".png"}
UPLOAD_TIMEZONE = timezone(timedelta(hours=7))
logger = logging.getLogger(__name__)


def _standard_document_filename(metadata: dict, extension: str) -> str | None:
    title = (metadata.get("document_title") or "").strip()
    sequence = (metadata.get("sequence_number") or "").strip()
    parts = [
        sequence,
        (metadata.get("document_type_code") or "").strip(),
        (metadata.get("issuing_unit") or "").strip(),
        title,
    ]
    if not all(parts) or not sequence.isdigit() or not sequence.lstrip("0"):
        return None
    name = "-".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", part).strip(" .-") for part in parts)
    name = re.sub(r"-{2,}", "-", name).strip(" .-")
    return f"{name}{extension.lower()}" if name else None


def _confirmed_document_filename(metadata: dict, original_filename: str) -> str:
    extension = Path(original_filename).suffix.lower()
    standard_name = _standard_document_filename(metadata, extension)
    if standard_name:
        return standard_name

    title = (metadata.get("document_title") or "").strip()
    if not title:
        return original_filename
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", title).strip(" .-")
    name = re.sub(r"-{2,}", "-", name)
    return f"{name}{extension}" if name else original_filename


DOCUMENT_TYPE_CODES = {
    "quyet dinh": "QĐ",
    "quyết định": "QĐ",
    "qđ": "QĐ",
    "qd": "QĐ",
    "cong van": "CV",
    "công văn": "CV",
    "cv": "CV",
    "bien ban": "BB",
    "biên bản": "BB",
    "bb": "BB",
    "thong bao": "TB",
    "thông báo": "TB",
    "tb": "TB",
    "ke hoach": "KH",
    "kế hoạch": "KH",
    "kh": "KH",
    "bao cao": "BC",
    "báo cáo": "BC",
    "bc": "BC",
}


def _normalize_naming_metadata(metadata: dict) -> dict:
    normalized = dict(metadata)
    sequence = re.sub(r"\D+", "", str(normalized.get("sequence_number") or ""))
    sequence = sequence.lstrip("0")
    normalized["sequence_number"] = sequence.zfill(2) if sequence else ""
    type_value = str(normalized.get("document_type_code") or "").strip()
    type_folded = unicodedata.normalize("NFKC", type_value).casefold()
    type_key = unicodedata.normalize("NFKD", type_folded).encode("ascii", "ignore").decode()
    type_key = re.sub(r"[^a-z0-9]+", " ", type_key).strip()
    normalized["document_type_code"] = (
        DOCUMENT_TYPE_CODES.get(type_folded)
        or DOCUMENT_TYPE_CODES.get(type_key)
        or DOCUMENT_TYPE_CODES.get(type_value.casefold())
        or type_value.upper()
    )
    for field in ("issuing_unit", "document_title"):
        value = str(normalized.get(field) or "").strip()
        value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", value)
        normalized[field] = re.sub(r"\s+", " ", value).strip(" .-")
    document_number = str(normalized.get("document_number") or "").strip()
    normalized["document_number"] = re.sub(r"\s*/\s*", "/", re.sub(r"\s+", " ", document_number))
    return normalized


def _document_filename_key(filename: str) -> str:
    normalized = unicodedata.normalize("NFKC", filename)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _next_document_sequence(type_code: str, issuing_unit: str) -> str:
    key = f"{type_code.casefold()}|{issuing_unit.casefold()}"
    counter = document_counters_collection.find_one_and_update(
        {"_id": key},
        {"$inc": {"value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return f"{int(counter['value']):02d}"


def _preview_document_sequence(type_code: str, issuing_unit: str) -> str:
    key = f"{type_code.casefold()}|{issuing_unit.casefold()}"
    counter = document_counters_collection.find_one({"_id": key}, {"value": 1})
    return f"{int((counter or {}).get('value', 0)) + 1:02d}"


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    doc_number: str | None = Field(default=None, min_length=1, max_length=50)
    doc_type: str | None = Field(default=None, max_length=20)
    content: str | None = None


async def _read_upload(file: UploadFile) -> tuple[str, bytes]:
    filename = basename(file.filename or "")
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Định dạng tệp chưa được hỗ trợ.")

    content = await file.read(document_storage.MAX_ATTACHMENT_BYTES + 1)
    if not content:
        raise HTTPException(status_code=422, detail="Tệp tải lên đang trống.")
    if len(content) > document_storage.MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=413, detail="Kích thước tệp tối đa là 10 MB.")

    return filename, content


def _document_response(document: dict, *, drive_names: dict[str, str] | None = None) -> dict:
    attachment = document.get("drive_file")
    local_path = document.get("file_path")
    document_id = str(document["_id"])
    live_name = drive_names.get(document_id) if drive_names is not None else None
    file_name = (live_name or attachment["name"]) if attachment else Path(local_path).name if local_path else None
    return {
        "id": document_id,
        "title": document["title"],
        "doc_number": document["doc_number"],
        "doc_type": document.get("doc_type", "internal"),
        "content": document.get("content"),
        "file_path": f"/api/documents/{document['_id']}/file" if attachment else local_path,
        "file_name": file_name,
        "file_mime_type": attachment.get("mime_type") if attachment else None,
        "drive_name_verified": live_name is not None if attachment and drive_names is not None else None,
        "storage_provider": "google_drive" if attachment else "local" if local_path else None,
        "storage_category": attachment.get("category") if attachment else None,
        "document_kind": document.get("document_kind"),
        "analysis_source": document.get("analysis_source"),
        "analysis_reason": document.get("analysis_reason"),
        "extraction_method": document.get("extraction_method"),
        "ocr_pages": document.get("ocr_pages", 0),
        "page_count": document.get("page_count", 0),
        "extraction_warnings": document.get("extraction_warnings", []),
        "category": document.get("category"),
        "status": document.get("status", "pending"),
        "ai_summary": document.get("ai_summary"),
        "sequence_number": document.get("sequence_number"),
        "document_number": document.get("document_number"),
        "document_type_code": document.get("document_type_code"),
        "issuing_unit": document.get("issuing_unit"),
        "document_title": document.get("document_title"),
        "naming_confidence": document.get("naming_confidence"),
        "naming_uncertain_fields": document.get("naming_uncertain_fields", []),
        "creator_id": document["creator_id"],
        "approver_id": document.get("approver_id"),
        "created_at": document["created_at"],
    }


def _read_and_analyze(
    filename: str, payload: bytes, created_at: datetime, binding: dict,
    content: str | None = None, *, include_summary: bool = True,
):
    with TemporaryDirectory(prefix="nexusoffice-doc-") as scratch:
        temporary_file = Path(scratch) / f"document{Path(filename).suffix.lower()}"
        temporary_file.write_bytes(payload)
        extraction = extract_text_from_file(str(temporary_file))
    extracted = extraction["text"][:250000]
    timestamp = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    analysis = analyze_document(
        filename, payload, extracted or content or "", timestamp.astimezone(UPLOAD_TIMEZONE).date(),
        existing_groups=document_storage.library_groups(binding),
        include_summary=include_summary,
    )
    return analysis, {
        "content": content or extracted or None,
        "ai_summary": analysis.summary,
        "category": analysis.category,
        "document_kind": analysis.kind,
        "analysis_source": analysis.source,
        "analysis_reason": analysis.reason,
        "extraction_method": extraction.get("method"),
        "ocr_pages": extraction.get("ocr_pages", 0),
        "page_count": extraction["page_count"],
        "extraction_warnings": extraction["warnings"],
    }


def _create_document(
    *,
    current_user: dict,
    title: str,
    doc_number: str,
    doc_type: str,
    content: str | None,
    upload: tuple[str, bytes] | None,
    upload_filename_override: str | None = None,
    naming_metadata: dict | None = None,
    preanalyzed: tuple[DocumentAnalysis, dict] | None = None,
) -> dict:
    normalized_number = doc_number.strip()
    if not (title.strip() and normalized_number and doc_type.strip()):
        raise HTTPException(status_code=422, detail="Tiêu đề, số hiệu và loại văn bản không được để trống.")
    if documents_collection.find_one({"doc_number": normalized_number}):
        raise HTTPException(status_code=400, detail="Số hiệu văn bản đã tồn tại.")

    now = datetime.now(timezone.utc)
    document = {
        "_id": ObjectId(),
        "title": title.strip(),
        "doc_number": normalized_number,
        "doc_type": doc_type.strip(),
        "content": content,
        "status": "pending",
        "creator_id": current_user["id"],
        "created_at": now,
    }
    attachment = None
    auto_summarize = system_config().get("ai_auto_summarize", True)
    if upload is None:
        document["ai_summary"] = summarize_document_text(content) if auto_summarize and content else None
    else:
        try:
            binding = document_storage.require_library()
        except GoogleWorkspaceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        filename, payload = upload
        if preanalyzed is None:
            analysis, fields = _read_and_analyze(
                filename, payload, now, binding, content, include_summary=auto_summarize,
            )
        else:
            analysis, fields = preanalyzed
        try:
            attachment_filename = upload_filename_override or analysis.filename
            attachment = document_storage.upload_attachment(binding, str(document["_id"]), analysis.category, attachment_filename, payload)
        except GoogleWorkspaceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        document.update({
            **fields,
            "category": attachment.metadata["category"],
            "original_filename": filename,
            "drive_file": attachment.metadata,
        })
        if naming_metadata:
            document.update({
                "sequence_number": naming_metadata.get("sequence_number"),
                "document_number": naming_metadata.get("document_number"),
                "document_type_code": naming_metadata.get("document_type_code"),
                "issuing_unit": naming_metadata.get("issuing_unit"),
                "document_title": naming_metadata.get("document_title"),
                "naming_confidence": naming_metadata.get("confidence"),
                "naming_uncertain_fields": naming_metadata.get("uncertain_fields", []),
                "naming_filename_key": naming_metadata.get("filename_key"),
            })
    try:
        documents_collection.insert_one(document)
    except DuplicateKeyError as exc:
        if attachment:
            attachment.discard()
        filename_key = naming_metadata.get("filename_key") if naming_metadata else None
        if filename_key and documents_collection.find_one({"naming_filename_key": filename_key}):
            raise HTTPException(status_code=409, detail="Tên tài liệu quy chuẩn đã tồn tại.") from exc
        raise HTTPException(status_code=400, detail="Số hiệu văn bản đã được sử dụng.") from exc
    except PyMongoError as exc:
        try:
            saved = documents_collection.find_one({"_id": document["_id"]})
            if saved is not None:
                return saved
            if attachment:
                attachment.discard()
        except PyMongoError:
            logger.warning("Could not verify final insert result for document %s.", document["_id"])
        raise HTTPException(status_code=503, detail="Chưa xác nhận được bản ghi tài liệu. Vui lòng kiểm tra danh sách trước khi thử lại.") from exc
    return document


@router.get("/api/documents/", response_model=list[DocumentResponse])
@router.get("/api/v1/documents", response_model=list[DocumentResponse])
def get_documents(
    response: Response,
    status: str | None = None,
    drive_only: bool = False,
    search: str | None = None,
    page: int = 1,
    limit: int = 100,
):
    query = {"status": status} if status else {}
    if search:
        import re
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"title": {"$regex": pattern, "$options": "i"}},
            {"doc_number": {"$regex": pattern, "$options": "i"}},
            {"content": {"$regex": pattern, "$options": "i"}},
        ]
    page = max(page, 1)
    limit = min(max(limit, 1), 100)
    documents = list(documents_collection.find(query).sort("created_at", DESCENDING).skip((page - 1) * limit).limit(limit))
    attachments = {str(document["_id"]): document["drive_file"] for document in documents if document.get("drive_file")}
    drive_names, missing_drive_documents = document_storage.current_attachment_names(attachments)
    missing_documents = [
        document for document in documents if str(document["_id"]) in missing_drive_documents
    ]
    for document in missing_documents:
        documents_collection.delete_one({
            "_id": document["_id"],
            "drive_file.id": document["drive_file"].get("id"),
        })
    not_on_drive = {
        str(document["_id"]) for document in documents if not document.get("drive_file")
    }
    excluded_documents = missing_drive_documents | (not_on_drive if drive_only else set())
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Drive-Missing-Count"] = str(len(missing_drive_documents))
    response.headers["X-Drive-Not-Stored-Count"] = str(len(not_on_drive) if drive_only else 0)
    return [
        _document_response(document, drive_names=drive_names)
        for document in documents
        if str(document["_id"]) not in excluded_documents
    ]


@router.patch("/api/v1/documents/{doc_id}", response_model=DocumentResponse)
def update_document(doc_id: str, payload: DocumentUpdate, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(doc_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
    document = documents_collection.find_one({"_id": ObjectId(doc_id)})
    if not document:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
    if current_user.get("role") not in {"admin", "manager"} and document["creator_id"] != current_user["id"]:
        raise HTTPException(status_code=403, detail="Bạn không có quyền sửa tài liệu này.")

    updates = payload.model_dump(exclude_none=True)
    for key in ("title", "doc_number", "doc_type", "content"):
        if key in updates and isinstance(updates[key], str):
            updates[key] = updates[key].strip()
    if "title" in updates and not updates["title"]:
        raise HTTPException(status_code=422, detail="Tiêu đề tài liệu không được để trống.")
    if "doc_number" in updates and not updates["doc_number"]:
        raise HTTPException(status_code=422, detail="Số hiệu tài liệu không được để trống.")
    if not updates:
        raise HTTPException(status_code=400, detail="Không có dữ liệu cập nhật.")
    try:
        updated = documents_collection.find_one_and_update(
            {"_id": ObjectId(doc_id)},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=409, detail="Số hiệu tài liệu đã tồn tại.") from exc
    record_audit(current_user, "update", "document", doc_id, changes=updates)
    return _document_response(updated)


@router.delete("/api/v1/documents/{doc_id}")
def delete_document_and_drive_file(doc_id: str, current_user: dict = Depends(require_roles("admin", "manager"))):
    if not current_user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")
    if not ObjectId.is_valid(doc_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
    document = documents_collection.find_one({"_id": ObjectId(doc_id)})
    if document is None:
        raise HTTPException(status_code=404, detail="Tài liệu không còn trong ứng dụng.")
    attachment = document.get("drive_file")
    if not attachment:
        result = documents_collection.delete_one({"_id": document["_id"]})
        local_path = document.get("file_path")
        if local_path:
            try:
                resolved = (UPLOAD_DIR.parent / local_path).resolve()
                if UPLOAD_DIR in resolved.parents and resolved.is_file():
                    resolved.unlink()
            except OSError:
                logger.warning("Không thể xóa tệp tài liệu cục bộ %s", local_path)
        record_audit(current_user, "delete", "document", doc_id, detail=document["title"])
        return {"deleted_document": result.deleted_count == 1, "drive_file_status": "local_only"}

    try:
        drive_status = document_storage.trash_library_attachment(attachment)
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    result = documents_collection.delete_one({
        "_id": document["_id"],
        "drive_file.id": attachment["id"],
    })
    record_audit(current_user, "delete", "document", doc_id, detail=document["title"])
    return {
        "deleted_document": result.deleted_count == 1,
        "drive_file_status": drive_status,
    }


@router.get("/api/v1/documents/storage")
def get_document_library_storage(current_user: dict = Depends(get_current_user)):
    try:
        return document_storage.library_status(current_user)
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/api/v1/documents/storage")
def activate_document_library_storage(current_user: dict = Depends(require_roles("admin", "manager"))):
    if not current_user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")
    try:
        return document_storage.activate_library(current_user)
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _attachment_document(doc_id: str) -> dict:
    if not ObjectId.is_valid(doc_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đính kèm.")
    document = documents_collection.find_one({"_id": ObjectId(doc_id)})
    if document is None or not (document.get("drive_file") or document.get("file_path")):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đính kèm.")
    return document


def _read_drive_attachment(attachment: dict) -> tuple[str, bytes]:
    try:
        return document_storage.download_named_attachment(attachment)
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _local_attachment_path(document: dict) -> Path:
    upload_root = UPLOAD_DIR.resolve()
    file_path = (upload_root.parent / document["file_path"]).resolve()
    if upload_root not in file_path.parents or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đính kèm.")
    return file_path


@router.get("/api/documents/{doc_id}/file")
def download_document_file(doc_id: str):
    document = _attachment_document(doc_id)

    attachment = document.get("drive_file")
    if attachment:
        name, payload = _read_drive_attachment(attachment)
        filename = quote(name, safe="")
        return Response(payload, media_type=attachment["mime_type"], headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{filename}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })

    file_path = _local_attachment_path(document)
    return FileResponse(file_path, filename=file_path.name)


@router.get("/api/documents/{doc_id}/word-preview")
def preview_word_document(doc_id: str, response: Response):
    document = _attachment_document(doc_id)
    attachment = document.get("drive_file")
    name = attachment["name"] if attachment else document["file_path"]
    if Path(name).suffix.lower() != ".docx":
        raise HTTPException(status_code=415, detail="Chế độ này chỉ hỗ trợ tệp Word DOCX.")

    if attachment:
        _, payload = _read_drive_attachment(attachment)
    else:
        with _local_attachment_path(document).open("rb") as source:
            payload = source.read(document_storage.MAX_ATTACHMENT_BYTES + 1)
        if len(payload) > document_storage.MAX_ATTACHMENT_BYTES:
            raise HTTPException(status_code=413, detail="Tệp vượt quá giới hạn xem trước 10 MB.")
    try:
        blocks = word_preview_blocks(payload)
    except (BadZipFile, KeyError, ValueError, XMLSyntaxError) as exc:
        raise HTTPException(status_code=422, detail="Không đọc được bố cục của tệp Word này.") from exc
    response.headers["Cache-Control"] = "private, no-store"
    return {"blocks": blocks}


@router.post("/api/documents/", response_model=DocumentResponse)
async def create_document(
    title: str = Form(..., min_length=1, max_length=200),
    doc_number: str = Form(..., min_length=1, max_length=50),
    doc_type: str = Form("internal", max_length=20),
    content: str | None = Form(None),
    file: UploadFile | None = File(None),
    current_user: dict = Depends(get_current_user),
):
    upload = await _read_upload(file) if file and file.filename else None
    document = await run_in_threadpool(
        _create_document,
        current_user=current_user, title=title, doc_number=doc_number, doc_type=doc_type,
        content=(content or "").strip() or None, upload=upload,
    )
    return _document_response(document)


@router.post("/api/v1/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    confirmed: bool = Form(False),
    sequence_number: str | None = Form(None),
    document_number: str | None = Form(None),
    document_type_code: str | None = Form(None),
    issuing_unit: str | None = Form(None),
    document_title: str | None = Form(None),
):
    upload = await _read_upload(file)
    filename, payload = upload
    try:
        binding = document_storage.require_library()
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    auto_summarize = system_config().get("ai_auto_summarize", True)
    analysis, fields = await run_in_threadpool(
        _read_and_analyze, filename, payload, now, binding, None, include_summary=auto_summarize,
    )
    metadata = {
        "sequence_number": (sequence_number or "").strip() if confirmed else analysis.sequence_number,
        "document_number": (document_number or "").strip() if confirmed else analysis.document_number,
        "document_type_code": (document_type_code or "").strip() if confirmed else analysis.document_type_code,
        "issuing_unit": (issuing_unit or "").strip() if confirmed else analysis.issuing_unit,
        "document_title": (document_title or "").strip() if confirmed else analysis.document_title,
        "confidence": 1.0 if confirmed else analysis.confidence,
        "uncertain_fields": [] if confirmed else list(analysis.uncertain_fields),
    }
    metadata = _normalize_naming_metadata(metadata)
    standard_name = _standard_document_filename(metadata, Path(filename).suffix)
    proposed_name = _confirmed_document_filename(metadata, filename)
    uncertain_fields = set(metadata["uncertain_fields"])
    naming_fields = {"sequence_number", "document_type_code", "issuing_unit", "document_title"}
    needs_confirmation = not confirmed and (
        not standard_name
        or not metadata["document_number"]
        or metadata["confidence"] < 0.75
        or bool(uncertain_fields & (naming_fields | {"document_number"}))
    )
    if needs_confirmation:
        return JSONResponse(
            status_code=202,
            content={
                "needs_confirmation": True,
                "original_filename": filename,
                "proposed_filename": proposed_name,
                "sequence_number": metadata["sequence_number"],
                "document_number": metadata["document_number"],
                "document_type_code": metadata["document_type_code"],
                "issuing_unit": metadata["issuing_unit"],
                "document_title": metadata["document_title"],
                "confidence": metadata["confidence"],
                "uncertain_fields": metadata["uncertain_fields"],
                "message": "Thiếu hoặc không chắc chắn một số thông tin. Vui lòng xác nhận trước khi lưu.",
            },
        )

    upload_filename = _confirmed_document_filename(metadata, filename)
    filename_key = _document_filename_key(upload_filename)
    try:
        name_exists = document_storage.attachment_name_exists(binding, upload_filename)
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if name_exists:
        raise HTTPException(status_code=409, detail=f"Tệp đã tồn tại trên Google Drive: {upload_filename}")
    duplicate_query = [
        {"drive_file.name": upload_filename},
        {"naming_filename_key": filename_key},
    ]
    if metadata["document_number"]:
        duplicate_query.append({"document_number": metadata["document_number"]})
    if documents_collection.find_one({"$or": duplicate_query}):
        raise HTTPException(status_code=409, detail="Tài liệu trùng số hiệu hoặc tên quy chuẩn đã lưu trong hệ thống.")

    metadata["filename_key"] = filename_key
    title = (metadata["document_title"] or Path(upload_filename).stem)[:200] or "Tài liệu mới"
    doc_number = (metadata["document_number"] or f"UPL-{uuid4().hex[:16].upper()}")[:50]
    document = await run_in_threadpool(
        _create_document,
        current_user=current_user, title=title, doc_number=doc_number,
        doc_type=metadata["document_type_code"] or "internal", content=None, upload=upload,
        upload_filename_override=upload_filename, naming_metadata=metadata,
        preanalyzed=(analysis, fields),
    )
    return _document_response(document)


@router.post("/api/v1/documents/{doc_id}/reanalyze")
def reanalyze_document(doc_id: str, current_user: dict = Depends(require_roles("admin", "manager"))):
    if not current_user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")
    if not ObjectId.is_valid(doc_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
    key = {"_id": ObjectId(doc_id)}
    task = uuid4().hex
    now = datetime.now(timezone.utc)
    document = documents_collection.find_one_and_update({
        **key, "status": "pending", "drive_file": {"$exists": True},
        "$or": [{"analysis_job": {"$exists": False}}, {"analysis_job.until": {"$lt": now}}],
    }, {"$set": {"analysis_job": {"id": task, "until": now + timedelta(minutes=15)}}}, return_document=ReturnDocument.AFTER)
    if document is None:
        if documents_collection.find_one(key, {"_id": 1}) is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
        raise HTTPException(status_code=409, detail="Chỉ đọc lại tệp Drive đang chờ duyệt và chưa có lượt xử lý khác.")

    claim = {**key, "analysis_job.id": task}
    attachment = document["drive_file"]
    filename = document.get("original_filename") or f"{document['title']}{Path(attachment['name']).suffix}"
    try:
        binding = document_storage.require_library()
        payload = document_storage.download_attachment(attachment)
        analysis, fields = _read_and_analyze(filename, payload, document["created_at"], binding)
        if not (fields["content"] or analysis.summary):
            warning = next(iter(fields["extraction_warnings"]), "Chưa đọc được nội dung tài liệu.")
            raise HTTPException(status_code=422, detail=warning)
        saved = documents_collection.find_one_and_update(
            {**claim, "status": "pending"}, {"$set": {**fields, "original_filename": filename}},
            return_document=ReturnDocument.AFTER,
        )
        if saved is None:
            raise HTTPException(status_code=409, detail="Tài liệu đã đổi trạng thái trong khi xử lý.")
        try:
            updated_attachment = document_storage.reclassify_attachment(binding, attachment, analysis.category, analysis.filename)
        except GoogleWorkspaceError as exc:
            return {"document": _document_response(saved), "drive_warning": str(exc)}
        updated = documents_collection.find_one_and_update(
            claim, {"$set": {"drive_file": updated_attachment}}, return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            raise HTTPException(status_code=409, detail="Tài liệu đã đổi trong khi lưu kết quả.")
        return {"document": _document_response(updated), "drive_warning": None}
    except GoogleWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    finally:
        documents_collection.update_one(claim, {"$unset": {"analysis_job": ""}})


@router.put("/api/documents/{doc_id}/approve", response_model=DocumentResponse)
def review_document(
    doc_id: str,
    action: str,
    current_user: dict = Depends(require_roles("admin", "manager")),
):
    if action not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Trạng thái duyệt không hợp lệ.")
    if not ObjectId.is_valid(doc_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy văn bản.")

    document = documents_collection.find_one_and_update(
        {"_id": ObjectId(doc_id), "status": "pending"},
        {"$set": {"status": action, "approver_id": current_user["id"]}},
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        if documents_collection.find_one({"_id": ObjectId(doc_id)}, {"_id": 1}):
            raise HTTPException(status_code=409, detail="Văn bản đã được xử lý.")
        raise HTTPException(status_code=404, detail="Không tìm thấy văn bản.")
    record_audit(current_user, action, "document", doc_id, detail=document["title"])
    return _document_response(document)
