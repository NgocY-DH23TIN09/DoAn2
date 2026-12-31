from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from hashlib import sha256
from secrets import token_urlsafe
import os
import smtplib
from email.message import EmailMessage
from pymongo.errors import DuplicateKeyError
from pydantic import BaseModel, Field

from backend.database import (
    auth_sessions_collection,
    db,
    departments_collection,
    google_workspace_collection,
    password_reset_tokens_collection,
    users_collection,
)
from backend.permissions import effective_permissions, has_permission, modules_for
from backend.schemas.auth import LoginRequest, ProfileResponse, RegisterRequest, TokenResponse, UserResponse
from backend.security import (
    create_access_token,
    get_algorithm,
    get_secret_key,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
bearer_scheme = HTTPBearer(auto_error=False)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=150)


class ResetPasswordByTokenRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


def _user_response(user: dict) -> dict:
    return {
        "id": str(user.get("_id", user.get("id"))),
        "full_name": user["full_name"],
        "email": user["email"],
        "username": user["username"],
        "phone": user.get("phone"),
        "position": user.get("position"),
        "company": user.get("company"),
        "role": user.get("role", "employee"),
    }


@router.post("/register", response_model=UserResponse)
def register(data: RegisterRequest):
    existing_user = users_collection.find_one({
        "$or": [{"email": data.email}, {"phone": data.phone}],
    })
    if existing_user:
        raise HTTPException(status_code=400, detail="Email hoặc số điện thoại đã được sử dụng.")

    new_user = {
        "full_name": data.full_name,
        "email": data.email,
        "username": f"user_{uuid4().hex}",
        "phone": data.phone,
        "position": data.position,
        "company": data.company,
        "password_hash": hash_password(data.password),
        "role": "employee",
        "created_at": datetime.now(timezone.utc),
    }
    try:
        result = users_collection.insert_one(new_user)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=400, detail="Tài khoản hoặc email đã được sử dụng") from exc

    new_user["_id"] = result.inserted_id
    return _user_response(new_user)


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest):
    user = users_collection.find_one({
        "$or": [
            {"username": data.username},
            {"email": data.username},
            {"phone": data.username},
        ],
    })
    if not user or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")

    token_payload = {"sub": str(user["_id"]), "role": user.get("role", "employee")}
    token = create_access_token(token_payload)
    import jwt as jwt_module
    claims = jwt_module.decode(token, get_secret_key(), algorithms=[get_algorithm()])
    now = datetime.now(timezone.utc)
    auth_sessions_collection.insert_one({
        "jti": claims["jti"],
        "user_id": str(user["_id"]),
        "created_at": now,
        "expires_at": datetime.fromtimestamp(claims["exp"], timezone.utc),
        "revoked": False,
    })
    return {"access_token": token, "token_type": "bearer"}


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập")

    try:
        payload = jwt.decode(
            credentials.credentials,
            get_secret_key(),
            algorithms=[get_algorithm()],
        )
        user_id = payload.get("sub")
        jti = payload.get("jti")
        if not isinstance(user_id, str) or not ObjectId.is_valid(user_id):
            raise HTTPException(status_code=401, detail="Token không hợp lệ")
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Token không hợp lệ hoặc đã hết hạn") from exc

    if jti and auth_sessions_collection.find_one({"jti": jti, "revoked": True}):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã bị thu hồi")

    user = users_collection.find_one({"_id": ObjectId(user_id)})
    if user is None:
        raise HTTPException(status_code=401, detail="Tài khoản không tồn tại")
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Tài khoản đã bị khóa.")

    user["id"] = str(user.pop("_id"))
    return user


def require_roles(*allowed_roles: str):
    def role_checker(current_user: dict = Depends(get_current_user)):
        role = current_user.get("role")
        if role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Bạn không có quyền thực hiện thao tác này.",
            )
        return current_user

    return role_checker


def require_module(module: str):
    def permission_checker(current_user: dict = Depends(get_current_user)):
        if current_user.get("role") == "admin":
            raise HTTPException(status_code=403, detail="Tài khoản Admin chỉ quản trị, không được truy cập chức năng nghiệp vụ.")
        if module == "schedules":
            if module not in modules_for(current_user.get("role", ""), current_user):
                raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập phân hệ này.")
            return current_user
        if module not in modules_for(current_user.get("role", ""), current_user):
            raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập phân hệ này.")
        return current_user

    return permission_checker


def require_action(module: str, action: str):
    def permission_checker(current_user: dict = Depends(get_current_user)):
        if current_user.get("role") == "admin" and module == "employees":
            return current_user
        if not has_permission(current_user, module, action):
            raise HTTPException(status_code=403, detail="Bạn không có quyền thực hiện thao tác này.")
        return current_user

    return permission_checker


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    user = users_collection.find_one({"_id": ObjectId(current_user["id"])})
    if not user or not verify_password(payload.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không đúng.")
    users_collection.update_one(
        {"_id": ObjectId(current_user["id"])},
        {"$set": {"password_hash": hash_password(payload.new_password)}},
    )
    auth_sessions_collection.update_many(
        {"user_id": current_user["id"]},
        {"$set": {"revoked": True}},
    )
    return {"message": "Đã đổi mật khẩu thành công."}


@router.post("/logout")
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập")
    try:
        payload = jwt.decode(credentials.credentials, get_secret_key(), algorithms=[get_algorithm()])
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ") from exc
    if jti := payload.get("jti"):
        auth_sessions_collection.update_one({"jti": jti}, {"$set": {"revoked": True}})
    return {"message": "Đã đăng xuất."}


@router.get("/sessions")
def list_sessions(current_user: dict = Depends(get_current_user)):
    items = auth_sessions_collection.find(
        {"user_id": current_user["id"], "revoked": {"$ne": True}},
    ).sort("created_at", -1).limit(20)
    return [
        {
            "id": str(item["_id"]),
            "created_at": item["created_at"].isoformat(),
            "expires_at": item["expires_at"].isoformat(),
        }
        for item in items
    ]


@router.get("/admin/system-overview", dependencies=[Depends(require_roles("admin"))])
def admin_system_overview(probe_integrations: bool = Query(False)):
    now = datetime.now(timezone.utc)
    total_accounts = users_collection.count_documents({})
    active_accounts = users_collection.count_documents({"is_active": {"$ne": False}})
    locked_accounts = users_collection.count_documents({"is_active": False})
    active_session_query = {
        "revoked": {"$ne": True},
        "expires_at": {"$gt": now},
    }
    online_user_ids = set(auth_sessions_collection.distinct("user_id", active_session_query))
    active_user_ids = {
        str(user["_id"])
        for user in users_collection.find({"is_active": {"$ne": False}}, {"_id": 1})
    }
    online_users = len(online_user_ids & active_user_ids)
    offline_users = max(total_accounts - online_users, 0)

    mongodb_status = "connected"
    mongodb_message = "Kết nối MongoDB hoạt động."
    try:
        db.command("ping")
    except Exception as exc:
        mongodb_status = "error"
        mongodb_message = f"Không thể kết nối MongoDB: {type(exc).__name__}"

    google_connection_count = google_workspace_collection.count_documents({
        "connection.email": {"$exists": True, "$ne": ""},
        "connection.client_id": {"$exists": True, "$ne": ""},
    })
    google_drive_status = "connected" if google_connection_count else "disconnected"

    gemini_status = "inactive"
    gemini_message = "Chưa cấu hình GEMINI_API_KEY."
    gemini_model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key and not gemini_key.lower().startswith("your_") and not probe_integrations:
        gemini_status = "configured"
        gemini_message = "Gemini AI đã cấu hình. Dùng Làm mới để kiểm tra phản hồi thực tế."
    elif gemini_key and not gemini_key.lower().startswith("your_"):
        try:
            from google import genai
            from google.genai import types

            with genai.Client(
                api_key=gemini_key,
                http_options=types.HttpOptions(timeout=10000),
            ) as client:
                response = client.models.generate_content(
                    model=gemini_model,
                    contents="Reply with OK.",
                )
            if (response.text or "").strip():
                gemini_status = "active"
                gemini_message = "Gemini AI phản hồi thành công."
            else:
                gemini_status = "error"
                gemini_message = "Gemini AI không trả về nội dung."
        except Exception as exc:
            gemini_status = "error"
            gemini_message = f"Gemini AI không phản hồi: {type(exc).__name__}"

    smtp_status = "inactive"
    smtp_message = "Chưa cấu hình SMTP_HOST."
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    if smtp_host and not probe_integrations:
        smtp_status = "configured"
        smtp_message = "SMTP_HOST đã cấu hình. Dùng Làm mới để kiểm tra kết nối thực tế."
    elif smtp_host:
        try:
            with smtplib.SMTP(
                smtp_host,
                int(os.getenv("SMTP_PORT", "587")),
                timeout=5,
            ) as smtp:
                smtp.ehlo()
                if os.getenv("SMTP_TLS", "true").lower() == "true":
                    smtp.starttls()
                    smtp.ehlo()
                smtp_username = os.getenv("SMTP_USERNAME", "").strip()
                smtp_password = os.getenv("SMTP_PASSWORD", "")
                if smtp_username:
                    smtp.login(smtp_username, smtp_password)
            smtp_status = "active"
            smtp_message = "SMTP kết nối thành công."
        except Exception as exc:
            smtp_status = "error"
            smtp_message = f"SMTP không kết nối được: {type(exc).__name__}"

    return {
        "accounts": {
            "total": total_accounts,
            "active": active_accounts,
            "locked": locked_accounts,
        },
        "presence": {
            "online": online_users,
            "offline": offline_users,
        },
        "departments": departments_collection.count_documents({}),
        "mongodb": {
            "status": mongodb_status,
            "message": mongodb_message,
        },
        "google_drive": {
            "status": google_drive_status,
            "connected_accounts": google_connection_count,
        },
        "gemini": {
            "status": gemini_status,
            "message": gemini_message,
            "model": gemini_model,
        },
        "smtp": {
            "status": smtp_status,
            "message": smtp_message,
            "host": smtp_host or None,
        },
        "updated_at": now.isoformat(),
    }


@router.delete("/sessions")
def revoke_sessions(current_user: dict = Depends(get_current_user)):
    auth_sessions_collection.update_many(
        {"user_id": current_user["id"]},
        {"$set": {"revoked": True}},
    )
    return {"message": "Đã thu hồi tất cả phiên đăng nhập."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest):
    identifier = payload.identifier.strip()
    if "@" in identifier:
        identifier = identifier.lower()
        user = users_collection.find_one({"email": identifier})
    else:
        normalized = "".join(char for char in identifier if char.isdigit() or char == "+")
        user = users_collection.find_one({"phone": normalized})

    if user:
        raw_token = token_urlsafe(32)
        token_hash = sha256(raw_token.encode()).hexdigest()
        expires_at = datetime.now(timezone.utc).replace(microsecond=0)
        expires_at = expires_at + timedelta(minutes=30)
        password_reset_tokens_collection.insert_one({
            "token_hash": token_hash,
            "user_id": str(user["_id"]),
            "expires_at": expires_at,
            "used": False,
        })
        smtp_host = os.getenv("SMTP_HOST", "").strip()
        if smtp_host:
            try:
                message = EmailMessage()
                message["Subject"] = "Đặt lại mật khẩu NexusOffice"
                message["From"] = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USERNAME", "").strip()
                message["To"] = user["email"]
                app_url = os.getenv("APP_URL", "http://127.0.0.1:8000").rstrip("/")
                message.set_content(
                    f"Mã đặt lại mật khẩu của bạn: {raw_token}\n"
                    f"Hoặc truy cập: {app_url}/login\nMã hết hạn sau 30 phút."
                )
                with smtplib.SMTP(
                    smtp_host,
                    int(os.getenv("SMTP_PORT", "587")),
                    timeout=10,
                ) as smtp:
                    smtp.ehlo()
                    if os.getenv("SMTP_TLS", "true").lower() == "true":
                        smtp.starttls()
                    smtp_username = os.getenv("SMTP_USERNAME", "").strip()
                    smtp_password = os.getenv("SMTP_PASSWORD", "")
                    if smtp_username:
                        smtp.login(smtp_username, smtp_password)
                    smtp.send_message(message)
            except Exception:
                password_reset_tokens_collection.update_one(
                    {"token_hash": token_hash},
                    {"$set": {"used": True}},
                )

    result = {"message": "Nếu tài khoản tồn tại, hướng dẫn đặt lại mật khẩu đã được gửi."}
    if user and os.getenv("APP_ENV", "development").strip().lower() != "production" and not os.getenv("SMTP_HOST", "").strip():
        result["reset_token"] = raw_token
    return result


@router.post("/reset-password")
def reset_password(payload: ResetPasswordByTokenRequest):
    token_hash = sha256(payload.token.encode()).hexdigest()
    reset = password_reset_tokens_collection.find_one({
        "token_hash": token_hash,
        "used": False,
        "expires_at": {"$gt": datetime.now(timezone.utc)},
    })
    if not reset:
        raise HTTPException(status_code=400, detail="Mã đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.")
    if not ObjectId.is_valid(reset["user_id"]):
        raise HTTPException(status_code=400, detail="Mã đặt lại mật khẩu không hợp lệ.")
    users_collection.update_one(
        {"_id": ObjectId(reset["user_id"])},
        {"$set": {"password_hash": hash_password(payload.new_password)}},
    )
    password_reset_tokens_collection.update_one(
        {"_id": reset["_id"]},
        {"$set": {"used": True}},
    )
    auth_sessions_collection.update_many(
        {"user_id": reset["user_id"]},
        {"$set": {"revoked": True}},
    )
    return {"message": "Đặt lại mật khẩu thành công."}


@router.get("/me", response_model=ProfileResponse)
def get_my_profile(current_user: dict = Depends(get_current_user)):
    return {
        **_user_response(current_user),
        "permissions": modules_for(current_user.get("role", ""), current_user),
        "permission_actions": effective_permissions(current_user),
    }
