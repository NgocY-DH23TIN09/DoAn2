# Phân tích chức năng hệ thống NexusOffice

## 1. Tổng quan

NexusOffice là ứng dụng văn phòng số nội bộ cho:

- Tài khoản, nhân sự và phân quyền.
- Văn bản/thư viện tài liệu.
- Công việc.
- Lịch làm việc.
- Cuộc họp và biên bản.
- Trình ký/phê duyệt.
- Báo cáo.
- Trợ lý AI.
- Google Calendar/Drive.

Backend FastAPI cung cấp API và trang HTML/Jinja. Frontend HTML/CSS/JavaScript thuần gọi API bằng fetch/Bearer JWT.

## 2. Vai trò và quyền

### Admin

- Quản trị tài khoản, phòng ban, cấu hình và audit.
- Dashboard Admin chỉ hiển thị nhân sự/settings theo UX hiện tại.
- Middleware cho Admin bypass các action edit/delete và route employees/settings/storage.
- `require_action()` cho Admin bypass module employees hoặc action edit/delete.
- Một số endpoint role-specific vẫn chỉ cho Admin hoặc Admin/Manager.
- Admin không được coi là Manager nghiệp vụ mặc định; quyền nghiệp vụ thường phụ thuộc route/exception.

### Manager

- Có toàn bộ view/add/edit/delete trên các module trong `MODULES`.
- Có quyền nghiệp vụ đầy đủ.
- Có thể tạo tài khoản Employee.
- Có thể chỉnh quyền Employee qua settings permission.
- Không thể chỉnh quyền Admin/Manager qua route permission user.

### Employee

- Quyền module/action lấy từ override tài khoản hoặc cấu hình role.
- Không có quyền mặc định trong `DEFAULT_PERMISSIONS["employee"]`.
- Có thể được cấp từng action view/add/edit/delete.
- `/api/auth/me` trả `permissions` và `permission_actions`.
- Frontend dùng `permission_actions` để hiển thị nút theo action.

## 3. Tài khoản và xác thực

- Đăng ký Employee.
- Login bằng username/email/phone và mật khẩu.
- JWT access token; logout/revoke sessions.
- Xem phiên đăng nhập.
- Đổi mật khẩu.
- Quên/reset mật khẩu qua email nếu SMTP được cấu hình.
- OAuth Google/Microsoft login.
- Tài khoản OAuth mới tạo role Employee.
- Tài khoản khóa không đăng nhập/tiếp tục API.
- Password hash dùng security module.
- Access token expiration/algorithm/secret đọc từ cấu hình.

## 4. Quản lý tài khoản theo phân quyền

### Xem tài khoản

- Route `GET /api/v1/employees/` yêu cầu `employees.view`.
- Admin/Manager có route role-specific hiện có; Employee chỉ cần quyền view.
- Manager xem toàn bộ danh sách.

### Tạo tài khoản

- Route POST `/api/v1/employees/` yêu cầu `employees.add`.
- Manager có add mặc định.
- Admin bypass employees.
- Employee có thể được cấp add.
- Employee/Manager chỉ tạo role employee.
- Admin có thể tạo role admin/manager/employee.
- Email phải không trùng.

### Sửa tài khoản

- Route PATCH `/api/v1/employees/{id}` yêu cầu `employees.edit`.
- Manager/Admin có edit mặc định/bypass.
- Employee có thể được cấp edit.
- Employee chỉ sửa tài khoản target role employee.
- Employee không đổi target role sang Admin/Manager.
- Employee có thể sửa thông tin, active/password theo schema.
- Đổi password thu hồi auth sessions.

### Xóa tài khoản

- Route DELETE `/api/v1/employees/{id}` yêu cầu `employees.delete`.
- Employee có thể được cấp delete.
- Employee chỉ xóa tài khoản target role employee.
- Không xóa tài khoản đang đăng nhập.
- Xóa auth sessions liên quan.

### Phân quyền tài khoản

- `GET/PUT /api/v1/settings/permissions/users` chỉ Admin/Manager.
- Employee không được cấp quyền phân quyền tài khoản qua route này.
- Manager không thể chỉnh quyền Admin/Manager.
- Permission user được lưu trong `users.permissions`.
- Permission actions có thể là list hoặc dict boolean.

## 5. Nhân sự và phòng ban

- Tìm kiếm/lọc danh sách nhân viên.
- Cập nhật họ tên, phone, position, department, role, active, password.
- Department list public sau authentication.
- Thêm/sửa/xóa department chỉ Admin.
- Manager không sửa department theo route hiện tại.

## 6. Văn bản và thư viện

- Tạo hồ sơ văn bản từ form hoặc upload.
- Upload PDF/DOCX/TXT/MD/CSV/JPG/JPEG/PNG, tối đa 10 MB.
- Trích xuất native text/OCR.
- Gemini phân loại/nhận diện metadata; fallback rule/regex.
- Upload thư viện trả đề xuất 202 để người dùng xác nhận.
- Sau xác nhận, chuẩn hóa tên, kiểm tra trùng, upload Drive, ghi MongoDB.
- Tên chuẩn cần đủ số thứ tự, loại, đơn vị, tên tài liệu và confidence.
- Drive là kho tệp mới; MongoDB lưu metadata/content/AI.
- Tệp cũ có thể còn lưu cục bộ.
- Xem/tải file, preview DOCX.
- Duyệt/từ chối văn bản.
- Reanalyze tài liệu.
- Kho Drive có status/activate/scan.
- Xóa tài liệu Drive có thể đưa file vào Trash và xóa record.

## 7. Trình ký

- Tạo phiếu loại nghỉ phép/chi phí/văn bản/mua sắm.
- Chọn người duyệt.
- Cấu hình một hoặc hai cấp.
- Trạng thái pending/approved/rejected.
- Duyệt/từ chối kèm comment.
- Lịch sử quyết định.
- Duyệt đồng thời dùng conditional update theo status/stage.
- Admin/Manager/Employee theo route/permission hiện có; cần đồng bộ middleware khi test.

## 8. Công việc

- Tạo task với title, description, priority, deadline, assignee.
- List/filter/search/pagination.
- Employee chỉ thấy task assignee của mình.
- Employee chỉ sửa/xóa task của mình theo route hiện tại.
- Manager/Admin theo role/permission middleware.
- Update status todo/in_progress/done.
- Task có thể tạo từ action-item cuộc họp.
- Task response trả ObjectId dạng chuỗi.

## 9. Lịch

- Tạo/sửa/xóa/search schedule.
- Scope personal/department/company.
- Employee xem personal, department của mình, company.
- Admin/Manager có quyền tạo/sửa lịch toàn đơn vị.
- Lưu UTC; datetime không timezone hiểu là UTC+7.
- Validate end > start.

## 10. Cuộc họp

- Tạo biên bản từ title/date/participants/raw notes.
- AI tóm tắt.
- Rule từ khóa tách action items.
- Lưu/tìm kiếm/sửa/xóa.
- Xuất DOCX.
- Tạo task từ action item.
- Google Meet tạo event Calendar.
- Google status/connect.

## 11. Google Workspace

- OAuth Google riêng cho Calendar/Drive.
- Status/connect/callback/delete connection.
- Calendar events.
- Drive files/list/upload.
- Google login OAuth khác OAuth Workspace.
- Luồng Calendar cũ dùng credentials.json/token cục bộ.
- Kho tài liệu Drive là luồng riêng.

## 12. Trợ lý AI

- Tóm tắt tài liệu.
- Phân tích đề xuất.
- Hỏi đáp tài liệu.
- Ask tìm kiếm token/cửa sổ ký tự, không embedding.
- Tối đa 500 tài liệu mỗi lượt.
- Tối đa 5 nguồn.
- Gemini lỗi/thiếu key → fallback.
- Lịch sử AI lưu `ai_interactions`.
- Lỗi lịch sử không làm mất response AI.

## 13. Báo cáo và cài đặt

- Overview: users, documents, approval, tasks, meetings, schedules.
- Export CSV/XLSX.
- Organization name/language/theme/auto summary/two-step approval.
- Permission role config.
- Permission user override.
- Audit logs.
- Theme/ngôn ngữ frontend có thể lưu localStorage.

## 14. Trang giao diện

- `/login`: login/register/reset.
- `/dashboard`: tổng quan, lịch, trình ký, nhân sự, reports/settings.
- `/documents`: thư viện/Wiki AI.
- `/tasks`: công việc.
- `/meetings`: biên bản/action items/Meet.
- `/google-workspace`: OAuth Calendar/Drive.
- `/demo`: demo frontend, không phải dữ liệu thật.
- `/api/health`: ping MongoDB.

## 15. Kiểm tra hiện tại

- Python compileall thành công.
- Employee permission test mới: 1 passed.
- Full pytest snapshot: 63 passed, 21 failed, 2 warnings.
- 21 lỗi chủ yếu 403 permission/middleware và expectation test cũ.
- Các test document storage/workflow có nhiều lỗi 403 do middleware role/action không đồng bộ.
- Không nên coi suite hiện tại xanh trước khi sửa code/test đồng bộ.
