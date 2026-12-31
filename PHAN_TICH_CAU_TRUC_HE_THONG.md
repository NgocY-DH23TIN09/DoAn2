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

- `MODULES`: employees, documents, tasks, meetings, document_archive, assistant, reports.
- `ACTIONS`: view, add, edit, delete.
- Manager có toàn bộ action trên toàn bộ module.
- Admin có `effective_permissions()` rỗng; middleware/router có ngoại lệ quản trị riêng.
- Employee lấy quyền override tài khoản nếu `permissions` là dict; nếu không, lấy cấu hình role trong `system_settings`; nếu không có thì dùng default role.
- `schedules` được xử lý đặc biệt bởi `has_permission()` vì lịch không nằm trong `MODULES`.

### `backend/routers/auth.py`

- Đăng ký, đăng nhập, JWT, logout, sessions, đổi/đặt lại mật khẩu.
- `get_current_user()` xác thực Bearer token và lấy user hiện tại.
- `require_roles()` kiểm tra role.
- `require_module()` kiểm tra module.
- `require_action()` kiểm tra action.
- `require_action()` hiện cho Admin bypass khi module `employees` hoặc action `edit/delete`; đây là ngoại lệ quản trị hiện tại.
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
- Middleware cho phép Admin truy cập employees, settings, document storage và mọi action edit/delete.
- Router `require_action()` cho Admin bypass employees hoặc edit/delete.
- Một số router dùng `require_roles("admin")` hoặc `require_roles("admin", "manager")` nên không theo action permission.
- Admin không dùng nghiệp vụ thường ngày theo UX dashboard; nhưng middleware/router có thể cho Admin edit/delete một số route.

### Manager

- `has_permission()` luôn true.
- `effective_permissions()` trả toàn bộ action cho toàn bộ module.
- Manager có quyền nghiệp vụ đầy đủ.
- Quản lý tài khoản Employee: tạo chỉ role employee, sửa/xóa tài khoản employee.
- Settings permission user chỉ cho Admin/Manager; Manager không thể chỉnh quyền Admin/Manager.

### Employee

- Quyền module/action lấy từ override tài khoản hoặc cấu hình role.
- `/api/auth/me` trả `permission_actions`.
- Employee có thể được cấp `employees.view/add/edit/delete`.
- Với `employees.add`, Employee chỉ tạo tài khoản role employee.
- Với `employees.edit`, Employee chỉ sửa tài khoản employee và không đổi role.
- Với `employees.delete`, Employee chỉ xóa tài khoản employee.
- Employee không thể cấp quyền cho tài khoản khác qua settings; route permission update chỉ Admin/Manager.

## 9. Các đường dẫn tương thích

- API có cả `/api/...` và `/api/v1/...`.
- Middleware ánh xạ route theo tiền tố; cần kiểm tra cả hai dạng.
- OAuth login Google/Microsoft khác OAuth Google Workspace Calendar/Drive.
- Google Calendar cũ dùng `credentials.json`/token cục bộ; Google Workspace mới dùng OAuth/config trong database.
- `/demo` là trang demo, không phải dữ liệu nghiệp vụ thật.

## 10. Giới hạn và rủi ro kiến trúc

- Router gắn trực tiếp database, khó test/maintain theo domain.
- Middleware permission và dependency permission có logic trùng lặp nhưng không hoàn toàn giống nhau.
- Admin bypass edit/delete trong middleware và require_action có thể làm test/API behavior khác route role-specific.
- Một số router dùng role trực tiếp thay vì action permission.
- Có nhiều luồng Google song song.
- Tệp Drive/cục bộ nằm ngoài MongoDB; backup database không bao gồm tệp.
- MongoDB và lịch sử AI có thể chứa dữ liệu nhạy cảm.
- Full pytest snapshot hiện tại: 63 passed, 21 failed, 2 warnings. Các lỗi chủ yếu là 403 permission/middleware và expectation cũ; cần sửa code/test đồng bộ trước khi coi suite xanh.

## 11. Kết luận

Hệ thống phù hợp quy mô nội bộ nhỏ/vừa nhưng đang ở giai đoạn modular monolith có nhiều luồng tương thích cũ. Khi phát triển, cần đồng bộ permission middleware, router dependency, frontend capability và test. Cần giữ ranh giới rõ giữa Admin quản trị, Manager nghiệp vụ và Employee được cấp action.
