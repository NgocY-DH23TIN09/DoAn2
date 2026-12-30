# Phân tích cấu trúc hệ thống NexusOffice

## 1. Kiểu kiến trúc

NexusOffice hiện được tổ chức theo mô hình **web application đơn khối (modular monolith)**:

- Một tiến trình FastAPI phục vụ trang HTML, tài nguyên tĩnh và API nghiệp vụ.
- Các nhóm API tách thành router theo miền chức năng.
- Router truy cập MongoDB qua các collection dùng chung; chưa có lớp repository/service tổng quát tách riêng cho từng miền.
- Một số nghiệp vụ tích hợp có module hỗ trợ riêng, nổi bật là phân tích tài liệu, Google Workspace và lưu tệp Drive.

Sơ đồ phụ thuộc khái quát:

```text
Trình duyệt
  ├── Jinja/HTML templates
  ├── JavaScript/CSS tĩnh
  └── REST API (Bearer JWT)
           │
           ▼
      main.py (FastAPI)
       ├── middleware, trang web, health check
       └── routers/*
            ├── auth / OAuth / permissions
            ├── nghiệp vụ: documents, tasks, meetings, ...
            └── modules hỗ trợ: AI, Google Workspace, audit
                    │
          ┌─────────┴──────────┐
          ▼                    ▼
      MongoDB          Gemini / Google APIs
                            │
                            └── Google Drive lưu tệp
```

## 2. Bản đồ thư mục và trách nhiệm

```text
DoAn2/
├── main.py
├── backend/
│   ├── main.py
│   ├── database.py
│   ├── models.py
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
│   └── static/
│       ├── js/
│       └── css/
├── ai_datasets/
├── tests/
├── requirements.txt
└── README.md
```

### Điểm khởi chạy và cấu hình ứng dụng

- `main.py` ở thư mục gốc tạo ứng dụng FastAPI, đăng ký router, mount `/static`, render template, xử lý middleware/lỗi và cung cấp `/api/health`.
- `backend/main.py` chỉ tái xuất đối tượng `app` từ module chính.
- Khi ứng dụng khởi động, lifespan kiểm tra/tạo schema-index MongoDB và chạy seed dữ liệu ban đầu.
- Cấu hình môi trường được đọc từ `.env` ở các module liên quan. MongoDB và `SECRET_KEY` là điều kiện để ứng dụng chính hoạt động.

### `backend/`

- `database.py`: khởi tạo MongoClient, chọn database, khai báo các collection và tạo index.
- `models.py`: các kiểu dữ liệu TypedDict cho một số entity MongoDB (User, Document, Task, Department).
- `schemas/`: schema Pydantic cho request/response được dùng chung, hiện gồm auth, document và task.
- `security.py`: băm/kiểm tra mật khẩu, tạo JWT và kiểm tra cấu hình khóa/thuật toán/thời hạn token.
- `permissions.py`: danh sách phân hệ, hành động và cách tính quyền theo vai trò/cấu hình.
- `seed.py`: khởi tạo hoặc xử lý tài khoản quản trị và tài khoản demo theo biến môi trường.
- `audit.py`: ghi nhật ký hành động nghiệp vụ.
- `document_storage.py`: quản lý kho Drive, tệp đính kèm, metadata và thao tác lưu/đọc/xóa.
- `document_preview.py`: trích xuất các khối văn bản/bảng từ DOCX để xem trước.
- `google_workspace.py`: cấu hình OAuth Workspace, mã hóa credential, đổi token và khởi tạo dịch vụ Google.
- `mongo_db.py`: kiểm tra khả năng truy cập kho cuộc họp.
- `routers/`: endpoint HTTP theo miền; định nghĩa route, kiểm tra đầu vào, gọi database và module tích hợp.

Các router hiện có:

| Router | Miền phụ trách |
| --- | --- |
| `auth.py` | Đăng ký/đăng nhập, JWT, phiên đăng nhập, đổi/đặt lại mật khẩu, thông tin người dùng và dependency phân quyền. |
| `oauth.py` | Đăng nhập OAuth Google/Microsoft; tách biệt với OAuth Workspace dùng cho lịch và Drive. |
| `documents.py` | CRUD văn bản, tải lên, lưu trữ, tải/xem trước tệp, nhận diện tên và duyệt văn bản. |
| `assistant.py` | Tóm tắt, phân tích đề xuất, phê duyệt đề xuất và hỏi đáp trên tài liệu. |
| `tasks.py` | Tạo, tìm kiếm, cập nhật và xóa công việc. |
| `meetings.py` | Biên bản họp, xuất DOCX, tạo công việc từ đầu việc và Google Meet. |
| `schedules.py` | Lịch cá nhân/phòng ban/toàn công ty và chuyển đổi múi giờ. |
| `approvals.py` | Phiếu trình ký, quy trình một/hai cấp và lịch sử phê duyệt. |
| `employees.py` | Tài khoản nhân viên và danh mục phòng ban. |
| `reports.py` | Chỉ số tổng quan và xuất CSV/XLSX. |
| `settings.py` | Cấu hình hệ thống, quyền người dùng, nhật ký kiểm toán. |
| `google_workspace.py` | Cấu hình/kết nối Google, Calendar events và Drive file API. |

### `ai_assistant/`

- `extractor.py`: trích xuất chữ từ PDF, DOCX, TXT, Markdown, CSV và ảnh.
- `ocr.py`: chuyển trang PDF scan/ảnh thành hình và nhận dạng tiếng Việt/Anh qua Tesseract.
- `document_analysis.py`: phân loại tài liệu, chọn nhóm, trích xuất thông tin đặt tên và dùng quy tắc dự phòng khi Gemini không sẵn sàng.
- `summarizer.py`: gọi Gemini để tóm tắt/hỏi đáp; cung cấp kết quả dự phòng khi thiếu key hoặc có lỗi.
- `history.py`: ghi lịch sử tương tác AI và báo trạng thái MongoDB/Gemini.

### `frontend/`

- `templates/`: các trang đăng nhập, dashboard, tài liệu, công việc, cuộc họp và Google Workspace.
- `static/js/`: mã tương tác phía trình duyệt. `auth.js` xử lý xác thực; `dashboard.js` xử lý dashboard, lịch, trình ký, nhân sự, báo cáo và cài đặt; các tệp `documents.js`, `tasks.js`, `meetings.js`, `google-workspace.js` xử lý từng màn hình nghiệp vụ.
- `document-viewer.js` và `document-download.js`: xem/tải tệp; `global-prefs.js` và `responsive.js`: tùy chọn giao diện và bố cục responsive.
- `static/css/`: style chung, theme, responsive, giao diện Google Workspace và giao diện thống nhất.
- Frontend gọi API qua `fetch`; JWT được gửi trong header Bearer. Việc ẩn/hiện màn hình theo quyền là hỗ trợ UX, còn quyền thực sự vẫn phải được backend kiểm tra.

### `ai_datasets/`

Thư mục chứa pipeline cấu hình, script sinh/kiểm tra dữ liệu và các tập dữ liệu **synthetic** cho thử nghiệm/phát triển AI. Theo mã nguồn hiện tại, các bộ dữ liệu này được script riêng sử dụng; luồng production của backend gọi Gemini và các quy tắc dự phòng, không nạp trực tiếp các tập dữ liệu vào runtime.

### `tests/`

Các bài kiểm thử tập trung vào ứng dụng/API, lịch sử AI, lưu trữ tài liệu, trích xuất/OCR, Google Workspace, seed dữ liệu và các hồi quy workflow. `conftest.py` thiết lập fixture dùng chung cho test.

## 3. Phân lớp xử lý request

Luồng request API điển hình:

1. Trình duyệt gửi HTTP request đến FastAPI; API nghiệp vụ thường đính kèm `Authorization: Bearer <JWT>`.
2. Middleware ở `main.py` áp dụng kiểm tra quyền tổng quát cho một số nhóm đường dẫn API.
3. Dependency tại router/endpoint kiểm tra user hiện tại, trạng thái hoạt động, vai trò hoặc quyền hành động.
4. Pydantic schema/model xác thực dữ liệu đầu vào ở các endpoint có khai báo schema.
5. Router chạy nghiệp vụ và gọi collection MongoDB hoặc module tích hợp.
6. API trả JSON, file response hoặc lỗi HTTP; giao diện cập nhật nội dung tương ứng.

Một số route giữ đường dẫn tương thích cũ; do đó có cả tiền tố `/api/...` và `/api/v1/...`. Các trang HTML được phục vụ bởi cùng tiến trình backend, không phải ứng dụng frontend độc lập có server API riêng.

## 4. Lưu trữ và quan hệ dữ liệu

MongoDB là nơi lưu tài khoản, quyền/cấu hình, văn bản, công việc, lịch, cuộc họp, trình ký, lịch sử AI và log. Những collection nổi bật:

| Collection | Vai trò |
| --- | --- |
| `users`, `departments` | Tài khoản, hồ sơ và phòng ban. |
| `documents`, `document_counters` | Metadata/nội dung văn bản và bộ đếm số thứ tự. |
| `tasks`, `meetings`, `schedules`, `approval_workflows` | Các bản ghi nghiệp vụ. |
| `system_settings`, `google_workspace_connections` | Cấu hình hệ thống, kho Drive và kết nối OAuth Workspace. |
| `oauth_login_states`, `auth_sessions`, `password_reset_tokens` | Trạng thái đăng nhập và vòng đời xác thực. |
| `ai_interactions`, `audit_logs` | Lịch sử AI và nhật ký kiểm toán. |

ID của bản ghi nghiệp vụ thường là ObjectId; các trường tham chiếu người dùng thường lưu ID dưới dạng chuỗi và được kiểm tra bởi mã ứng dụng, không có cơ chế khóa ngoại tự động.

Metadata văn bản nằm trong MongoDB. Tệp thư viện mới nằm trên Google Drive; hồ sơ MongoDB lưu ID, tên, MIME type, thư mục và chủ sở hữu liên quan. Các tệp cũ có thể vẫn được lưu cục bộ. Vì vậy, khôi phục đầy đủ cần phối hợp dữ liệu MongoDB với tệp Drive/cục bộ.

## 5. Tích hợp và biên hệ thống

- **Gemini:** phân tích, phân loại, tóm tắt và hỏi đáp; có thể tắt bằng cách không cấu hình API key.
- **Tesseract/OCR:** chạy phía máy chủ cho ảnh và trang PDF scan; yêu cầu cài dữ liệu ngôn ngữ.
- **Google Workspace:** OAuth Calendar/Drive; credential và token Workspace được mã hóa trong database. Thư viện tài liệu sử dụng Drive riêng làm kho dùng chung.
- **Google/Microsoft OAuth login:** phục vụ đăng nhập, không đồng nghĩa với kết nối Calendar/Drive.
- **SMTP:** chỉ cần cho gửi hướng dẫn đặt lại mật khẩu qua email.
- **Tệp ngoài:** DOCX/PDF được xử lý tại backend; Drive là dịch vụ lưu trữ ngoài, không nằm trong bản sao MongoDB.

## 6. Các đặc tính và giới hạn kiến trúc

- Đây là monolith triển khai đơn giản, nhưng router đang đảm nhiệm khá nhiều việc (HTTP validation, nghiệp vụ và truy vấn MongoDB); không có ranh giới domain/service nhất quán ở toàn dự án.
- `database.py` khởi tạo MongoDB dùng chung cho backend; lịch sử AI có module lấy MongoDB collection riêng dựa trên biến môi trường. Cần giữ cấu hình database nhất quán giữa các module.
- Có kiểu dữ liệu và schema Pydantic, nhưng chúng chưa bao phủ toàn bộ entity/API; một số request model được định nghĩa trực tiếp trong router.
- Các kết nối Google, Gemini, Tesseract và SMTP là phụ thuộc ngoài tùy chọn theo từng chức năng; MongoDB và secret xác thực là phụ thuộc nền tảng bắt buộc.
- Một số luồng tương thích cũ (ví dụ OAuth Calendar dùng `credentials.json` và token cục bộ) tồn tại song song với luồng Google Workspace mới.
- `/demo` là trang minh họa riêng. Không nên xem nó là một môi trường backend độc lập hoặc nguồn dữ liệu nghiệp vụ thật.

## 7. Kết luận

Cấu trúc hiện tại phù hợp cho một ứng dụng nội bộ quy mô nhỏ/vừa: FastAPI làm lớp điều phối trung tâm, router chia theo nghiệp vụ, MongoDB lưu dữ liệu, frontend template/JavaScript được phục vụ cùng ứng dụng, còn AI và Google được đóng gói thành các module tích hợp. Điểm cần lưu ý khi bảo trì là router còn gắn trực tiếp với database, nhiều luồng Google tồn tại song song và dữ liệu tệp nằm ngoài MongoDB; các thay đổi liên miền cần kiểm tra đồng thời quyền truy cập, route, giao diện, collection và tích hợp liên quan.
