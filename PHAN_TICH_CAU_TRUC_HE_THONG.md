# Phân tích cấu trúc hệ thống NexusOffice

## 1. Kiểu kiến trúc

NexusOffice là **modular monolith** bằng Python/FastAPI:

- Một tiến trình FastAPI phục vụ trang HTML, tài nguyên tĩnh và REST API.
- Router được tách theo miền nghiệp vụ nhưng nhiều router vẫn truy cập MongoDB trực tiếp.
- Frontend là HTML/CSS/JavaScript thuần, được phục vụ cùng backend.
- MongoDB lưu dữ liệu nghiệp vụ; Google Drive/Calendar, Gemini, SMTP và OCR là tích hợp ngoài.
- Không có service/repository tổng quát riêng cho mọi miền; router thường vừa kiểm tra HTTP, vừa xử lý nghiệp vụ, vừa truy vấn database.

```text
Trình duyệt
  ├── Jinja templates / HTML
  ├── JavaScript / CSS tĩnh
  └── REST API Bearer JWT
           │
           ▼
      main.py (FastAPI)
       ├── lifespan/startup
       ├── middleware
       ├── trang HTML, static, health
       └── backend/routers/*
            ├── auth/OAuth/permissions
            ├── documents/tasks/meetings/schedules/approvals
            ├── employees/reports/settings
            └── assistant/google_workspace
                    │
          ┌─────────┴────────────┐
          ▼                      ▼
       MongoDB          Gemini / Google / SMTP / OCR
```

## 2. Điểm khởi chạy

- `main.py` tạo `FastAPI`, mount `/static`, render Jinja, đăng ký router và middleware.
- `backend/main.py` tái xuất `app` từ module chính để tương thích lệnh/triển khai cũ.
- Lifespan chạy `ensure_database_schema()` rồi `seed_data()`.
- Startup MongoDB hiện thử tối đa 5 lần khi `ConnectionFailure`, delay 2 giây/lần.
- Nếu vẫn lỗi, startup ném `RuntimeError` và Uvicorn không khởi động.
- `get_secret_key()`, `get_algorithm()` và `get_access_token_expire_minutes()` được gọi lúc import để kiểm tra cấu hình xác thực.
- `/api/health` ping MongoDB và trả 503 nếu database không phản hồi.

## 3. Bản đồ thư mục

```text
DoAn2/
├── main.py
├── backend/
│   ├── database.py
│   ├── security.py
│   ├── permissions.py
│   ├── seed.py
│   ├── audit.py
│   ├── document_storage.py
│   ├── document_preview.py
│   ├── google_workspace.py
│   ├── mongo_db.py
│   ├── schemas/
│   └── routers/
├── ai_assistant/
├── frontend/
│   ├── templates/
│   └── static/js/css/
├── ai_datasets/
├── tests/
├── requirements.txt
└── README.md
```

### `backend/database.py`

- Đọc `MONGODB_URI`, `MONGODB_DATABASE` từ `.env`.
- Tạo `MongoClient` với `serverSelectionTimeoutMS=5000`.
- Khai báo collection dùng chung.
- `ensure_database_schema()` ping database rồi tạo index unique/partial/index tìm kiếm.

### `backend/permissions.py`

- `MODULES`: employees, documents, tasks, meetings, approvals, document_archive, assistant, reports, schedules.
- `ACTIONS`: view, add, edit, delete.
- Manager dùng per-user permissions nếu có; nếu không có override, dùng cấu hình role trong `system_settings`; nếu không có cấu hình, manager có toàn bộ action trên toàn bộ module.
- Admin có `effective_permissions()` rỗng; `require_module()` từ chối truy cập nghiệp vụ.
- `require_action()` chỉ cho Admin bypass module `employees`; Admin không bypass edit/delete nữa.
- Middleware `enforce_api_permissions()` đã bỏ exception Admin edit/delete; Admin nghiệp vụ bị 403, trừ employees/settings/document storage.
- `schedules` đã nằm trong `MODULES`; không còn xử lý đặc biệt ngoài MODULES.
- Employee lấy quyền override tài khoản nếu `permissions` là dict; nếu không, lấy cấu hình role trong `system_settings`; nếu không có thì dùng default role.

### `backend/routers/auth.py`

- Đăng ký, đăng nhập, JWT, logout, sessions, đổi/đặt lại mật khẩu.
- `get_current_user()` xác thực Bearer token và lấy user hiện tại.
- `require_roles()` kiểm tra role.
- `require_module()` kiểm tra module.
- `require_action()` kiểm tra action.
- `require_action()` hiện cho Admin bypass khi module `employees`; Admin không bypass action edit/delete.
- `/api/auth/me` trả `permissions` và `permission_actions`.

### Router hiện có

| Router | Trách nhiệm |
| --- | --- |
| auth | JWT, phiên, đăng ký/login/reset |
| oauth | OAuth Google/Microsoft login |
| employees | tài khoản nhân viên, phòng ban |
| settings | cấu hình, quyền user, audit |
| documents | CRUD, upload, preview/download, Drive, duyệt |
| assistant | tóm tắt, phân tích, hỏi đáp, proposal |
| tasks | công việc và assignee |
| meetings | biên bản, DOCX, action-items, Google Meet |
| schedules | lịch cá nhân/phòng ban/công ty |
| approvals | phiếu trình ký và quyết định |
| reports | overview, CSV/XLSX |
| google_workspace | OAuth Workspace, Calendar, Drive |

## 4. Frontend

- `frontend/templates/` chứa login, dashboard, documents, tasks, meetings, google_workspace.
- `frontend/static/js/` chứa logic fetch API.
- `dashboard.js` dùng `dashboardUser.permissions` và `permission_actions` để ẩn/hiện nút.
- Dashboard shell dùng iframe cho Công việc, Tài liệu, Phòng họp và Google Workspace; các trang con vẫn giữ API/JS hiện có.
- Sidebar Admin có 6 mục: Tổng quan hệ thống, Quản lý nhân viên, Quản lý phòng ban, Kho lưu trữ & Tích hợp, Nhật ký hoạt động, Cài đặt & Phân quyền.
- Admin đăng nhập tự chuyển sang Tổng quan hệ thống.
- `auth.js` lưu access token và xử lý session.
- `documents.js`, `tasks.js`, `meetings.js`, `google-workspace.js` xử lý từng màn hình.
- Ẩn nút phía frontend chỉ là UX; backend vẫn là nguồn quyền cuối cùng.

## 5. AI và tích hợp

- `ai_assistant/extractor.py`: trích xuất PDF/DOCX/TXT/MD/CSV/ảnh.
- `ocr.py`: OCR PDF/ảnh bằng Tesseract.
- `document_analysis.py`: phân loại/nhận diện metadata, Gemini rồi fallback regex/rule.
- `summarizer.py`: Gemini và fallback.
- `history.py`: lịch sử tương tác AI trong MongoDB.
- `google_workspace.py`: OAuth, token, Calendar, Drive.
- `document_storage.py`: kho tài liệu Drive và metadata.
- `document_preview.py`: preview DOCX.
- Gemini, Google, SMTP, OCR là tùy chọn theo chức năng; MongoDB và secret xác thực là nền tảng.

## 6. Phân lớp request

1. Trình duyệt gọi API, thường kèm Bearer JWT.
2. Middleware `enforce_api_permissions()` ánh xạ một số URL/method sang module/action.
3. Dependency router kiểm tra JWT, role, module/action.
4. Pydantic schema kiểm tra request khi endpoint có model.
5. Router gọi MongoDB/module tích hợp.
6. Response JSON/file hoặc HTTP error.

Middleware và dependency có thể kiểm tra cùng một route. Cần duy trì đồng bộ ánh xạ URL/action khi thêm route mới.

## 7. Dữ liệu MongoDB

Các collection nổi bật:

| Collection | Nội dung |
| --- | --- |
| users | tài khoản, role, permissions, hồ sơ |
| departments | phòng ban |
| documents | metadata/nội dung/AI/Drive |
| document_counters | bộ đếm số thứ tự |
| tasks | công việc |
| meetings | biên bản |
| schedules | lịch |
| approval_workflows | phiếu trình ký |
| system_settings | cấu hình và permissions |
| google_workspace_connections | kết nối Workspace |
| oauth_login_states | OAuth login state |
| auth_sessions | phiên JWT |
| password_reset_tokens | token đặt lại mật khẩu |
| ai_interactions | lịch sử AI |
| audit_logs | nhật ký kiểm toán |

ObjectId được trả API dưới dạng chuỗi. Quan hệ người dùng thường lưu ID chuỗi và được kiểm tra bằng code, không có foreign key database.

## 8. Phân quyền hiện tại

### Admin

- `effective_permissions()` rỗng.
- `require_module()` chặn Admin truy cập nghiệp vụ.
- `require_action()` cho Admin bypass module employees để quản trị nhân sự.
- Middleware đã bỏ Admin edit/delete mọi module; Admin nghiệp vụ 403.
- `require_roles("admin", "manager")` còn lại chủ yếu storage POST; cần kiểm tra từng route.
- Admin Dashboard/Sidebar chỉ quản trị: overview, nhân viên, phòng ban, storage/integration, audit, settings.
- Admin không được dùng nghiệp vụ chính; middleware/require_module chặn Admin.

### Manager

- `has_permission()` kiểm tra action trong `effective_permissions()`.
- `effective_permissions()` dùng per-user override hoặc role config; nếu không có config, manager fallback toàn bộ action.
- Manager có quyền nghiệp vụ theo effective permissions.
- Quản lý tài khoản Employee: tạo chỉ role employee, sửa/xóa tài khoản employee.
- Settings permission user chỉ Admin; Manager không còn chỉnh quyền tài khoản.

### Employee

- Quyền module/action lấy từ override tài khoản hoặc cấu hình role.
- `/api/auth/me` trả `permission_actions`.
- Employee có thể được cấp `employees.view/add/edit/delete`.
- Với `employees.add`, Employee chỉ tạo tài khoản role employee.
- Với `employees.edit`, Employee chỉ sửa tài khoản employee và không đổi role.
- Với `employees.delete`, Employee chỉ xóa tài khoản employee.
- Employee không thể cấp quyền cho tài khoản khác; route permission update chỉ Admin.

## 9. Các đường dẫn tương thích

- API có cả `/api/...` và `/api/v1/...`.
- Middleware ánh xạ route theo tiền tố; cần kiểm tra cả hai dạng.
- OAuth login Google/Microsoft khác OAuth Google Workspace Calendar/Drive.
- Google Calendar cũ dùng `credentials.json`/token cục bộ; Google Workspace mới dùng OAuth/config trong database.
- `/demo` là trang demo, không phải dữ liệu nghiệp vụ thật.

## 10. Giới hạn và rủi ro kiến trúc

- Router gắn trực tiếp database, khó test/maintain theo domain.
- Middleware permission và dependency permission có logic trùng lặp nhưng không hoàn toàn giống nhau.
- Middleware Admin edit/delete đã đồng bộ 403 nghiệp vụ.
- Route role-specific `require_roles("admin","manager")` còn lại chủ yếu storage POST; cần kiểm tra từng route.
- Một số router dùng role trực tiếp thay vì action permission.
- Có nhiều luồng Google song song.
- Tệp Drive/cục bộ nằm ngoài MongoDB; backup database không bao gồm tệp.
- MongoDB và lịch sử AI có thể chứa dữ liệu nhạy cảm.
- Python/pytest chưa được chạy trong môi trường kiểm tra hiện tại. Không có snapshot pytest mới đáng tin cậy.
- Test cũ expect Admin truy cập nghiệp vụ và dashboard href cũ; cần cập nhật theo Admin quản trị-only và dashboard iframe.
- OAuth login Google/Microsoft đã insert `auth_sessions`; online/offline Admin overview tính OAuth.
- Gemini/SMTP status cấu hình-only trả `status="configured"`; chỉ probe thực tế trả `active`.
- Tổng quan Admin không còn thẻ SMTP; Kho lưu trữ & Tích hợp không còn SMTP detail/card.
- `main.py` startup trực tiếp không còn `webbrowser.open`; không tự mở browser/tab.
- Google Calendar success link dùng `APP_URL`, không hardcode localhost.
- Storage Manager dùng chung Google Admin chỉ khi binding owner là Admin hoặc chưa có binding và có Admin active.
- Audit log cũ thiếu result hiển thị `unknown/Không xác định`, không giả định success.
- Department delete còn race count → delete; cần transaction/atomic nếu muốn tuyệt đối.
- Google Workspace Calendar/Drive API chưa có require_module Admin; Admin có thể dùng Calendar/Drive nếu gọi API trực tiếp.

## 11. Kết luận

Hệ thống phù hợp quy mô nội bộ nhỏ/vừa nhưng đang ở giai đoạn modular monolith có nhiều luồng tương thích cũ. Khi phát triển, cần đồng bộ permission middleware, router dependency, frontend capability và test. Cần giữ ranh giới rõ giữa Admin quản trị, Manager nghiệp vụ và Employee được cấp action.
