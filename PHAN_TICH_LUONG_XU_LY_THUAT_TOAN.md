# Phân tích luồng xử lý và thuật toán

## 1. Startup ứng dụng

```text
Import main.py
  → đọc secret/algorithm/token expiry
  → mount static/template
  → include routers
  → FastAPI lifespan
      → ensure_database_schema()
      → seed_data()
      → yield
```

`ensure_database_schema()` ping MongoDB rồi tạo index. Startup MongoDB retry:

1. Thử `initialize_database()` gồm schema + seed.
2. Nếu `ConnectionFailure`, đợi 2 giây.
3. Thử lại tối đa 5 lần.
4. Nếu vẫn lỗi, ném RuntimeError.

`NetworkTimeout` là subclass của `ConnectionFailure`, nên được retry.

## 2. Request API và permission

```text
Request
 → middleware enforce_api_permissions
 → dependency get_current_user
 → require_roles/require_module/require_action
 → Pydantic validation
 → router nghiệp vụ
 → MongoDB/module ngoài
 → response/error
```

### Middleware

`enforce_api_permissions()`:

- Bỏ qua OPTIONS, auth, oauth, health.
- Ánh xạ URL sang module.
- Decode JWT thủ công để lấy user.
- Map method:
  - GET → view
  - POST → add
  - PUT/PATCH → edit
  - DELETE → delete
- Admin: cho phép employees, settings, document storage và mọi edit/delete.
- Admin: chặn add/view route nghiệp vụ không thuộc exception.
- Employee/Manager: `has_permission()` kiểm tra action.

### Router dependency

- `get_current_user`: decode JWT, lấy user DB, kiểm tra active.
- `require_roles`: role exact.
- `require_module`: module access.
- `require_action`: action permission.
- `require_action` Admin bypass employees hoặc edit/delete.

Hai lớp permission có thể khác nhau. Route role-specific không dùng action permission.

## 3. Permission Employee account

```text
Employee request
 → require_action("employees", action)
 → has_permission
 → effective_permissions
 → override users.permissions
 → hoặc system_config.permissions[employee]
 → hoặc default
```

### Xem

`GET /api/v1/employees/` yêu cầu employees.view.

### Tạo

`POST /api/v1/employees/` yêu cầu employees.add.

- Employee/Manager chỉ tạo role employee.
- Admin có thể tạo role khác.
- Email không trùng.
- Password hash.
- Insert user.
- Audit.

### Sửa

`PATCH /api/v1/employees/{id}` yêu cầu employees.edit.

- Target phải tồn tại.
- Nếu actor Employee:
  - target role phải employee
  - payload role phải None hoặc employee
- Updates không null.
- Password hash và revoke sessions.
- Find/update.
- Audit.

### Xóa

`DELETE /api/v1/employees/{id}` yêu cầu employees.delete.

- Actor Employee chỉ xóa target role employee.
- Không xóa chính mình.
- Delete user và auth sessions.
- Audit.

### Permission user

`PUT /api/v1/settings/permissions/users/{id}` chỉ Admin/Manager.

- Target phải Employee.
- Validate module/action.
- Lưu `users.permissions`.
- Employee không tự cấp quyền cho tài khoản khác.

## 4. Login và JWT

```text
POST /api/auth/login
 → tìm username/email/phone
 → verify password
 → kiểm tra is_active
 → tạo JWT
 → lưu auth session
 → trả access_token
```

`GET /api/auth/me`:

- Decode JWT.
- Lấy user.
- Trả profile.
- Trả `permissions` module.
- Trả `permission_actions` action từng module.

## 5. Upload tài liệu

```text
Chọn file
 → validate extension/empty/10 MB
 → extract_text_from_file
 → PDF native/OCR
 → analyze_document
 → Gemini hoặc fallback
 → trả 202 đề xuất
 → người dùng xác nhận
 → normalize name
 → check duplicate
 → upload Drive
 → insert MongoDB
 → pending approval
```

### Extract

- PDF: pypdf native text.
- Trang thiếu text/scan/ảnh lớn dùng OCR.
- OCR PDF dùng PDFium, giới hạn 20 trang, 12MP ảnh.
- DOCX: paragraph/table.
- TXT/MD/CSV: UTF-8.
- JPG/PNG: EXIF/grayscale/contrast/resize/OCR.

### Analyze

1. Chuẩn hóa text.
2. Gemini nếu có key.
3. Fallback rule/regex nếu Gemini lỗi/thiếu.
4. Trả loại, nhóm, title, summary, số hiệu, mã loại, đơn vị, tên tài liệu, confidence.
5. Tên chuẩn chỉ ghép khi đủ thành phần và confidence.

### Confirm/save

- Upload thư viện yêu cầu xác nhận.
- Normalize số thứ tự/mã loại.
- Check tên Drive và MongoDB.
- Upload Drive trước.
- Insert MongoDB sau.
- Lỗi insert có rollback/check record để tránh duplicate.
- Status pending.

## 6. Ask tài liệu

```text
Câu hỏi
 → casefold/bỏ dấu/đ→d
 → token
 → loại stopword
 → validate selected IDs
 → lấy 500 tài liệu mới nhất
 → chia cửa sổ 700, step 400
 → score token
 → chọn tối đa 5 source
 → Gemini answer hoặc trả source
```

Điểm:

- 5 điểm mỗi token khớp.
- +8 nếu câu hỏi ký và đoạn có dòng chữ ký.
- title cộng token.
- Cần ít nhất ceil(n/2) token.

Không phải embedding/vector/full-text semantic.

## 7. Tóm tắt

- Gemini prompt giữ ý chính/số liệu/điều kiện/thời hạn.
- Thiếu key/lỗi → fallback.
- OCR fallback trích “về việc”, điều khoản.
- Lịch sử AI lưu MongoDB.
- Lỗi lịch sử không làm mất response.

## 8. Action items cuộc họp

```text
Raw notes
 → summarizer
 → split lines
 → strip bullet
 → match từ khóa
 → action items
 → nếu không match → mặc định rà soát
 → user chọn assignee/deadline
 → create task
```

Từ khóa: cần, phải, giao, hoàn thành, trước ngày, phụ trách, triển khai, kiểm tra.

Không nhận dạng người chịu trách nhiệm/ngày hạn bằng NLP.

## 9. Trình ký

```text
Create approval
 → normalize approver IDs
 → validate active users
 → one/two step config
 → pending stage 1
 → decide
 → conditional update status/stage
 → reject → rejected
 → final approve → approved
 → stage1 approve in two-step → stage2 pending
```

Conditional update chống duyệt đồng thời:

- `_id`
- `status=pending`
- `approval_stage=current`

Nếu request khác đã update, request còn lại nhận conflict 409.

## 10. Lịch

- Datetime có timezone → UTC.
- Không timezone → gán UTC+7.
- Validate end > start.
- Visibility:
  - personal owner
  - department
  - company
- Sort start_time.

## 11. Task

- Employee query assignee_id = user id.
- Employee update/delete chỉ task assignee của mình.
- Manager/Admin theo role/middleware.
- Update status dùng patch riêng.
- Task response ObjectId string.

## 12. Google

### OAuth login

Google/Microsoft login tạo/đăng nhập user.

### Workspace

Google Workspace OAuth riêng cho Calendar/Drive.

- Config/connection DB.
- Calendar events.
- Drive files/upload.
- Delete connection.

### Calendar cũ

`credentials.json` và token cục bộ vẫn tồn tại song song.

## 13. Validation snapshot

- Compileall thành công.
- Test Employee permission mới: passed.
- Full pytest: 63 passed, 21 failed.
- Failures chủ yếu 403 permission/middleware.
- Test document storage/workflow có expectation cũ hoặc route/action không đồng bộ.
- Không coi suite xanh cho đến khi code/test đồng bộ.
