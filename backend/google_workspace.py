import hashlib
import hmac
import json
import logging
import os
import re
from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httplib2
import requests
from cryptography.fernet import Fernet, InvalidToken
from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build

from backend.database import BASE_DIR, google_workspace_collection
from backend.security import get_secret_key

CALLBACK_PATH = "/auth/google/callback"
LEGACY_CALLBACK_PATH = "/api/v1/google/callback"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
SCOPES = ("openid", "https://www.googleapis.com/auth/userinfo.email", CALENDAR_SCOPE, DRIVE_SCOPE)
REQUEST_TIMEOUT = 15
CLIENT_CONFIG_ID = "oauth_client_config"
CLIENT_SECRET_PURPOSE = b"nexusoffice/google-workspace/client/v1"
logger = logging.getLogger(__name__)


class GoogleWorkspaceError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str


def _allowed_redirect(uri: str) -> bool:
    try:
        url = urlsplit(uri)
    except ValueError:
        return False
    secure_origin = url.scheme == "https" or (
        url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
    )
    return bool(
        secure_origin and url.hostname and url.path == CALLBACK_PATH
        and not (url.username or url.password or url.query or url.fragment)
    )


def has_personal_client_config(user_id: str) -> bool:
    return google_workspace_collection.find_one(
        {"_id": user_id, "oauth_client.client_id": {"$exists": True}},
        {"_id": 1},
    ) is not None


def load_client(origin: str | None = None, user_id: str | None = None) -> OAuthClient:
    saved = None
    if user_id:
        saved = google_workspace_collection.find_one({"_id": user_id}, {"oauth_client": 1})
        saved = saved.get("oauth_client") if saved else None
    if not saved:
        saved = google_workspace_collection.find_one({"_id": CLIENT_CONFIG_ID})
    if saved:
        try:
            encrypted = saved["client_secret"]
            secret = _credential_cipher(CLIENT_SECRET_PURPOSE).decrypt(encrypted.encode()).decode()
            redirect_uri = saved["redirect_uri"]
            parsed_redirect = urlsplit(redirect_uri)
            if parsed_redirect.path == LEGACY_CALLBACK_PATH:
                redirect_uri = parsed_redirect._replace(path=CALLBACK_PATH).geturl()
            if not _allowed_redirect(redirect_uri):
                raise ValueError("Invalid saved OAuth redirect URI")
            return OAuthClient(saved["client_id"], secret, redirect_uri)
        except (InvalidToken, KeyError, AttributeError, TypeError, UnicodeError, ValueError) as exc:
            raise GoogleWorkspaceError("Không đọc được cấu hình OAuth đã lưu. Hãy nhập lại cấu hình Google Cloud.") from exc
    return _load_client_file(origin)


def _load_client_file(origin: str | None) -> OAuthClient:
    filename = os.getenv("GOOGLE_WORKSPACE_CLIENT_FILE", "").strip() or "google_workspace_credentials.json"
    try:
        client = json.loads((BASE_DIR / filename).read_text(encoding="utf-8-sig"))["web"]
        client_id = client["client_id"]
        client_secret = client["client_secret"]
        if not all(isinstance(value, str) and value.strip() for value in (client_id, client_secret)):
            raise ValueError("Incomplete OAuth client")
    except FileNotFoundError as exc:
        raise GoogleWorkspaceError("NexusOffice chưa có cấu hình OAuth cho Google Lịch và Drive.") from exc
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise GoogleWorkspaceError("Tệp OAuth Google Workspace phải là JSON của client loại Web application.") from exc

    redirect_uri = os.getenv("GOOGLE_WORKSPACE_REDIRECT_URI", "").strip()
    if not redirect_uri:
        registered = client.get("redirect_uris") or []
        if not isinstance(registered, list):
            raise GoogleWorkspaceError("Danh sách redirect URI trong tệp OAuth Google không hợp lệ.")
        redirects = [uri for uri in registered if isinstance(uri, str) and _allowed_redirect(uri)]
        redirect_uri = next((uri for uri in redirects if uri == f"{origin}{CALLBACK_PATH}"), "")
        if not redirect_uri and redirects:
            redirect_uri = redirects[0]
    if not _allowed_redirect(redirect_uri):
        raise GoogleWorkspaceError(f"Cần đăng ký redirect URI kết thúc bằng {CALLBACK_PATH} trên Google Cloud.")
    return OAuthClient(client_id, client_secret, redirect_uri)


def validate_client_config(client_id: str, client_secret: str, redirect_uri: str) -> OAuthClient:
    client_id = client_id.strip()
    client_secret = client_secret.strip()
    if not _allowed_redirect(redirect_uri):
        raise GoogleWorkspaceError("Địa chỉ nhận cấp quyền phải dùng HTTPS hoặc localhost.", 422)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}\.apps\.googleusercontent\.com", client_id):
        raise GoogleWorkspaceError("Client ID OAuth phải kết thúc bằng .apps.googleusercontent.com.", 422)
    if not re.fullmatch(r"[!-~]{12,256}", client_secret):
        raise GoogleWorkspaceError("Client Secret OAuth chưa hợp lệ. Hãy kiểm tra lại giá trị từ Google Cloud.", 422)
    return OAuthClient(client_id, client_secret, redirect_uri)


def save_client_config(client: OAuthClient, user_id: str) -> None:
    encrypted = _credential_cipher(CLIENT_SECRET_PURPOSE).encrypt(client.client_secret.encode()).decode()
    google_workspace_collection.update_one({"_id": user_id}, {"$set": {"oauth_client": {
        "client_id": client.client_id,
        "client_secret": encrypted,
        "redirect_uri": client.redirect_uri,
        "updated_at": datetime.now(timezone.utc),
        "updated_by": user_id,
    }}}, upsert=True)


def secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def authorization_url(client: OAuthClient, state: str, verifier: str, *, email: str | None = None) -> str:
    challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "client_id": client.client_id,
        "redirect_uri": client.redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent" if email else "select_account consent",
    }
    if email:
        params["login_hint"] = email
    return f"{AUTH_URL}?" + urlencode(params)


def exchange_code(client: OAuthClient, code: str, verifier: str) -> tuple[Credentials, str]:
    try:
        response = requests.post(TOKEN_URL, data={
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "redirect_uri": client.redirect_uri,
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
        }, timeout=REQUEST_TIMEOUT, allow_redirects=False)
        response.raise_for_status()
        token = response.json()
        granted = set(token.get("scope", "").split())
        if not set(SCOPES) <= granted:
            raise GoogleWorkspaceError("Hãy cấp đủ quyền Google Lịch, Google Drive và email tài khoản.", 422)
        if not token.get("access_token") or not token.get("refresh_token"):
            raise GoogleWorkspaceError("Google chưa trả về quyền truy cập ngoại tuyến.", 502)

        credentials = Credentials(
            token=token["access_token"],
            refresh_token=token["refresh_token"],
            token_uri=TOKEN_URL,
            client_id=client.client_id,
            client_secret=client.client_secret,
            scopes=SCOPES,
            expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=int(token["expires_in"])),
        )
        profile_response = requests.get(
            USERINFO_URL,
            headers={"Authorization": f"Bearer {credentials.token}"},
            timeout=REQUEST_TIMEOUT,
        )
        profile_response.raise_for_status()
        profile = profile_response.json()
        if profile.get("email_verified") is not True or not isinstance(profile.get("email"), str) or not profile["email"]:
            raise GoogleWorkspaceError("Google chưa xác minh địa chỉ email của tài khoản này.", 422)
        return credentials, profile["email"]
    except (requests.RequestException, KeyError, AttributeError, TypeError, ValueError) as exc:
        raise GoogleWorkspaceError("Không thể hoàn tất cấp quyền từ Google.", 502) from exc


def _credential_cipher(purpose: bytes = b"nexusoffice/google-workspace/v1") -> Fernet:
    key = hmac.digest(get_secret_key().encode(), purpose, "sha256")
    return Fernet(urlsafe_b64encode(key))


def _seal_credentials(credentials: Credentials) -> str:
    payload = credentials.to_json(strip=("client_id", "client_secret", "token_uri", "scopes"))
    return _credential_cipher().encrypt(payload.encode()).decode()


def save_connection(user_id: str, state_hash: str, client: OAuthClient, credentials: Credentials, email: str) -> bool:
    account_key = secret_hash(client.client_id + ":" + email.casefold())
    values = {"connection": {
        "id": uuid4().hex,
        "client_id": client.client_id,
        "email": email,
        "credentials": _seal_credentials(credentials),
    }, f"saved_accounts.{account_key}": {"client_id": client.client_id, "email": email}}
    previous = google_workspace_collection.find_one({"_id": user_id}, {"connection": 1}) or {}
    previous = previous.get("connection", {})
    if previous.get("email") and previous.get("client_id"):
        previous_key = secret_hash(previous["client_id"] + ":" + previous["email"].casefold())
        if previous_key != account_key:
            values[f"saved_accounts.{previous_key}"] = {
                "client_id": previous["client_id"], "email": previous["email"],
            }
    result = google_workspace_collection.update_one(
        {"_id": user_id, "pending.state_hash": state_hash, "pending.claimed": True},
        {"$set": values, "$unset": {"pending": ""}},
    )
    return result.matched_count == 1


def saved_accounts(user_id: str, client: OAuthClient) -> list[dict]:
    record = google_workspace_collection.find_one(
        {"_id": user_id}, {"saved_accounts": 1, "connection.email": 1, "connection.client_id": 1}
    ) or {}
    accounts = {
        account["email"].casefold(): account["email"]
        for account in record.get("saved_accounts", {}).values()
        if account.get("client_id") == client.client_id and account.get("email")
    }
    connection = record.get("connection", {})
    active_email = connection.get("email") if connection.get("client_id") == client.client_id else None
    if active_email:
        accounts[active_email.casefold()] = active_email
    return [
        {"email": email, "connected": bool(active_email and email.casefold() == active_email.casefold())}
        for email in sorted(accounts.values(), key=str.casefold)
    ]


def disconnect_connection(user_id: str) -> None:
    record = google_workspace_collection.find_one({"_id": user_id}, {"connection": 1}) or {}
    connection = record.get("connection", {})
    changes = {"$unset": {"connection": "", "pending": ""}}
    if connection.get("email") and connection.get("client_id"):
        key = secret_hash(connection["client_id"] + ":" + connection["email"].casefold())
        changes["$set"] = {f"saved_accounts.{key}": {
            "email": connection["email"], "client_id": connection["client_id"],
        }}
    # Preserve remembered accounts, including connections created before this feature.
    query = {"_id": user_id}
    if connection:
        query["connection.id"] = connection["id"]
    else:
        query["connection"] = {"$exists": False}
    google_workspace_collection.update_one(query, changes)


def connected_email(user_id: str, client: OAuthClient) -> str | None:
    record = google_workspace_collection.find_one(
        {"_id": user_id, "connection.client_id": client.client_id}, {"connection.email": 1}
    )
    return record["connection"]["email"] if record else None


def get_service(
    user_id: str, api: str, version: str, *,
    expected_email: str | None = None, expected_client_id: str | None = None,
):
    client = load_client(user_id=user_id)
    if expected_client_id is not None and client.client_id != expected_client_id:
        raise GoogleWorkspaceError("Hãy khôi phục OAuth client đã dùng để kết nối kho Drive.", 409)
    query = {"_id": user_id, "connection.client_id": client.client_id}
    if expected_email is not None:
        query["connection.email"] = expected_email
    record = google_workspace_collection.find_one(query)
    if not record:
        message = "Hãy kết nối lại đúng tài khoản Google đang sở hữu kho Drive." if expected_email else "Bạn chưa kết nối tài khoản Google Workspace."
        raise GoogleWorkspaceError(message, 409)

    connection = record["connection"]
    try:
        info = json.loads(_credential_cipher().decrypt(connection["credentials"].encode()))
        info.update(client_id=client.client_id, client_secret=client.client_secret)
        credentials = Credentials.from_authorized_user_info(info, scopes=SCOPES)
    except (InvalidToken, KeyError, TypeError, ValueError) as exc:
        raise GoogleWorkspaceError("Không đọc được quyền Google đã lưu. Hãy kết nối lại.", 409) from exc

    if not credentials.valid:
        try:
            credentials.refresh(GoogleAuthRequest())
        except RefreshError as exc:
            error_text = str(exc).lower()
            known_markers = ("invalid_grant", "invalid_client", "expired", "revoked")
            reason = next((marker for marker in known_markers if marker in error_text), "unknown")
            permanent = reason != "unknown"
            logger.warning(
                "Google Workspace token refresh failed (type=RefreshError, permanent=%s, reason=%s).",
                permanent,
                reason,
            )
            if permanent:
                disconnect_connection(user_id)
            raise GoogleWorkspaceError(
                "Quyền Google đã hết hạn, bị thu hồi hoặc OAuth client không hợp lệ. Hãy kết nối lại tài khoản."
                if permanent
                else "Không làm mới được quyền Google. Hãy thử kết nối lại.",
                409,
            ) from exc
        except GoogleAuthError as exc:
            error_text = str(exc).lower()
            permanent = any(marker in error_text for marker in (
                "invalid_grant", "invalid_client", "expired", "revoked",
            ))
            logger.warning(
                "Google Workspace token refresh failed (type=%s, permanent=%s).",
                type(exc).__name__, permanent,
            )
            if permanent:
                disconnect_connection(user_id)
            status = 409 if permanent else (502 if getattr(exc, "retryable", False) else 409)
            detail = (
                "Quyền Google đã hết hạn hoặc bị thu hồi. Hãy kết nối lại tài khoản."
                if permanent
                else "Không làm mới được quyền Google. Hãy thử kết nối lại."
            )
            raise GoogleWorkspaceError(detail, status) from exc
        result = google_workspace_collection.update_one(
            {"_id": user_id, "connection.id": connection["id"], "connection.credentials": connection["credentials"]},
            {"$set": {"connection.credentials": _seal_credentials(credentials)}},
        )
        if not result.matched_count and not google_workspace_collection.find_one(
            {"_id": user_id, "connection.id": connection["id"]}, {"_id": 1}
        ):
            raise GoogleWorkspaceError("Kết nối Google đã thay đổi. Hãy tải lại trang.", 409)

    transport = AuthorizedHttp(credentials, http=httplib2.Http(timeout=REQUEST_TIMEOUT))
    return build(api, version, http=transport, cache_discovery=False, static_discovery=True)
