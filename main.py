import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pymongo.errors import ConnectionFailure, PyMongoError
import jwt
from bson import ObjectId

from backend.database import MONGODB_DATABASE, db, ensure_database_schema, users_collection
from backend.permissions import has_permission
from backend.routers import (
    approvals,
    assistant,
    auth,
    documents,
    employees,
    google_workspace,
    meetings,
    oauth,
    reports,
    schedules,
    settings,
    tasks,
)
from backend.security import (
    get_access_token_expire_minutes,
    get_algorithm,
    get_secret_key,
)
from backend.seed import seed_data

logger = logging.getLogger(__name__)


def initialize_database() -> None:
    ensure_database_schema()
    seed_data()


@asynccontextmanager
async def lifespan(app: FastAPI):
    max_attempts = 5
    retry_delay_seconds = 2
    for attempt in range(1, max_attempts + 1):
        try:
            await run_in_threadpool(initialize_database)
            break
        except ConnectionFailure as exc:
            if attempt == max_attempts:
                logger.exception(
                    "MongoDB vẫn không khả dụng sau %s lần thử.",
                    max_attempts,
                )
                raise RuntimeError(
                    "Không thể kết nối MongoDB sau 5 lần thử. "
                    "Kiểm tra Atlas/replica set và kết nối mạng."
                ) from exc
            logger.warning(
                "MongoDB chưa sẵn sàng (lần %s/%s): %s. Sẽ thử lại sau %s giây.",
                attempt,
                max_attempts,
                exc,
                retry_delay_seconds,
            )
            await asyncio.sleep(retry_delay_seconds)
    yield


app = FastAPI(
    title="Văn phòng số tích hợp trợ lý AI",
    description="Hệ thống quản lý văn bản, workflow và công việc hành chính nội bộ",
    version="1.0.0",
    lifespan=lifespan,
)

BASE_DIR = Path(__file__).resolve().parent
get_secret_key()
get_algorithm()
get_access_token_expire_minutes()
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "frontend" / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "frontend" / "templates"))


@app.middleware("http")
async def disable_document_asset_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in {"/documents", "/static/js/documents.js"}:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.middleware("http")
async def enforce_api_permissions(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)
    if path.startswith("/api/auth/") or path.startswith("/api/v1/oauth") or path.startswith("/api/oauth") or path == "/api/health":
        return await call_next(request)

    module = None
    if path.startswith("/api/v1/employees"):
        module = "employees"
    elif path.startswith("/api/v1/reports") or path.startswith("/api/reports"):
        module = "reports"
    elif path.startswith("/api/v1/assistant") or path.startswith("/api/assistant"):
        module = "assistant"
    elif path.startswith("/api/v1/schedules"):
        module = "schedules"
    elif path.startswith("/api/v1/tasks") or path.startswith("/api/tasks"):
        module = "tasks"
    elif path.startswith("/api/v1/approvals"):
        module = "approvals"
    elif path.startswith("/api/v1/meetings") or path.startswith("/api/meetings"):
        module = "meetings"
    elif "/documents/storage" in path:
        module = "document_archive"
    elif "/documents" in path:
        module = "documents"

    if module:
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer ") and len(authorization.split(" ", 1)[1]) > 0:
            try:
                payload = jwt.decode(
                    authorization.split(" ", 1)[1],
                    get_secret_key(),
                    algorithms=[get_algorithm()],
                )
                user_id = payload.get("sub")
                user = users_collection.find_one({"_id": ObjectId(user_id)}) if isinstance(user_id, str) and ObjectId.is_valid(user_id) else None
            except (jwt.InvalidTokenError, TypeError, ValueError):
                user = None
            action = {"GET": "view", "POST": "add", "PUT": "edit", "PATCH": "edit", "DELETE": "delete"}.get(request.method)
            if path.endswith("/approvals/approvers") and request.method == "GET":
                action = "add"
            if "/approvals/" in path and path.endswith("/decide") and request.method == "POST":
                action = "edit"
            if user is not None and user.get("role") == "admin":
                if (
                    module == "employees"
                    or module == "approvals"
                    or path.startswith("/api/v1/settings")
                    or path == "/api/v1/documents/storage"
                    or action in {"edit", "delete"}
                ):
                    return await call_next(request)
                return JSONResponse(status_code=403, content={"detail": "Tài khoản Admin chỉ được sửa, xóa và quản trị tài khoản."})
            if user is not None and action and not has_permission(user, module, action):
                return JSONResponse(status_code=403, content={"detail": "Bạn không có quyền thực hiện thao tác này."})
    return await call_next(request)

# Đăng ký toàn bộ router của hệ thống
app.include_router(assistant.router)
app.include_router(auth.router)
app.include_router(oauth.router)
app.include_router(google_workspace.router)
app.include_router(google_workspace.callback_alias_router)
app.include_router(documents.router)
app.include_router(meetings.router)
app.include_router(tasks.router)
app.include_router(schedules.router)
app.include_router(approvals.router)
app.include_router(employees.router)
app.include_router(reports.router)
app.include_router(settings.router)


@app.get("/frontend")
@app.get("/frontend/")
@app.get("/frontend/index.html")
@app.get("/index.html")
def legacy_demo_redirect():
    return RedirectResponse(url="/demo")


@app.get("/demo")
def demo_page():
    return FileResponse(BASE_DIR / "frontend" / "index.html")


@app.get("/")
@app.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.head("/", include_in_schema=False)
def login_page_head():
    return Response(status_code=200)


@app.get("/dashboard")
def dashboard_page(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html", context={})


def _is_embedded_frame(request: Request) -> bool:
    return request.headers.get("sec-fetch-dest", "").lower() == "iframe"


@app.get("/google-workspace")
def google_workspace_page(request: Request):
    if not _is_embedded_frame(request):
        return RedirectResponse(url="/dashboard?module=google-workspace")
    return templates.TemplateResponse(request=request, name="google_workspace.html", context={})


@app.get("/tasks")
def tasks_page(request: Request):
    if not _is_embedded_frame(request):
        return RedirectResponse(url="/dashboard?module=tasks")
    return templates.TemplateResponse(request=request, name="tasks.html", context={})


@app.get("/documents")
def documents_page(request: Request):
    if not _is_embedded_frame(request):
        return RedirectResponse(url="/dashboard?module=documents")
    return templates.TemplateResponse(request=request, name="documents.html", context={})


@app.get("/meetings")
def meetings_page(request: Request):
    if not _is_embedded_frame(request):
        return RedirectResponse(url="/dashboard?module=meetings")
    return templates.TemplateResponse(request=request, name="meetings.html", context={})


@app.get("/api/health")
def health_check():
    try:
        db.command("ping")
    except PyMongoError:
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": MONGODB_DATABASE},
        )
    return {"status": "healthy", "database": MONGODB_DATABASE}


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    logger.debug("Handled 404 for %s (%s)", request.url.path, type(exc).__name__)
    return JSONResponse(status_code=404, content={"detail": "Không tìm thấy tài nguyên."})


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, exc):
    logger.exception(
        "Unhandled application error on %s %s (%s): %s",
        request.method,
        request.url.path,
        type(exc).__name__,
        exc,
    )
    error_code = type(exc).__name__
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"Máy chủ đang gặp lỗi xử lý ({error_code}). Vui lòng thử lại sau.",
            "error_type": error_code,
        },
    )


if __name__ == "__main__":
    import uvicorn, webbrowser, threading

    def open_browser():
        webbrowser.open("http://127.0.0.1:8000")

    threading.Timer(1.5, open_browser).start()
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
