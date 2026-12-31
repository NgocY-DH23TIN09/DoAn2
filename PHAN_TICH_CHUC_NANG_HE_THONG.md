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
- Dashboard Admin có Tổng quan hệ thống, nhân viên, phòng ban, storage/integration, audit, settings.
- `require_module()` chặn Admin truy cập nghiệp vụ.
- `require_action()` chỉ cho Admin bypass module employees.
- Middleware đã bỏ Admin edit/delete mọi module; Admin nghiệp vụ 403.
- Một số endpoint role-specific `require_roles("admin","manager")` vẫn cho Admin; cần kiểm tra từng route.

### Manager

- Nếu không có per-user override và không có role config, Manager có toàn bộ action.
- Nếu có role config/per-user override, Manager dùng quyền cấu hình đó.
- Có quyền nghiệp vụ theo effective permissions.
- Có thể tạo tài khoản Employee.
- Không còn chỉnh quyền tài khoản; chỉ Admin chỉnh quyền per-user.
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

- `GET/PUT /api/v1/settings/permissions/users` chỉ Admin.
- Employee không được cấp quyền phân quyền tài khoản qua route này.
- Manager không còn chỉnh quyền tài khoản.
- Permission user được lưu trong `users.permissions`.
- Permission actions có thể là list hoặc dict boolean.

## 5. Nhân sự và phòng ban

- Tìm kiếm/lọc danh sách nhân viên.
- Cập nhật họ tên, phone, position, department, role, active, password.
- Department list chỉ Admin.
- Thêm/sửa/xóa department chỉ Admin.
- Manager không sửa/xóa department; chỉ Admin.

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
- Manager có thể dùng Google connection của Admin để kích hoạt/đồng bộ kho khi binding owner là Admin hoặc chưa có binding và có Admin active.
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

## 13. Tổng quan Admin, audit, storage

- Tổng quan Admin: tài khoản active/locked, online/offline auth_sessions, phòng ban, MongoDB, Google Drive, Gemini.
- OAuth login Google/Microsoft đã insert auth_sessions.
- Audit Admin: search tên/email, date, action, pagination, detail từ audit_logs.
- Storage Admin: Google status, account Google, document library, total documents, Gemini config.
- Storage Admin có nút kiểm tra kết nối và kích hoạt/đồng bộ.
- Gemini/SMTP status cấu hình-only trả configured; probe thực tế trả active/error.
- Tổng quan Admin không còn thẻ SMTP.
- Kho lưu trữ & Tích hợp không còn SMTP card/detail.

## 14. Báo cáo và cài đặt

- Overview: users, documents, approval, tasks, meetings, schedules.
- Export CSV/XLSX.
- Organization name/language/theme/auto summary/two-step approval.
- Permission role config.
- Permission user override.
- Schedules được bổ sung vào bảng phân quyền.
- Search/filter department/role cho permission user.
- Thu gọn/mở rộng permission từng nhân viên.
- Export JSON backup cấu hình/quyền.
- Audit logs.
- Theme/ngôn ngữ frontend có thể lưu localStorage.

## 15. Trang giao diện

- `/login`: login/register/reset.
- `/dashboard`: dashboard shell, iframe Công việc/Tài liệu/Phòng họp/Google, tab lịch/trình ký/nhân sự/reports/settings.
- Admin shell chỉ hiển thị 6 menu Admin.
- `/documents`: thư viện/Wiki AI.
- `/tasks`: công việc.
- `/meetings`: biên bản/action items/Meet.
- `/google-workspace`: OAuth Calendar/Drive.
- `/demo`: demo frontend, không phải dữ liệu thật.
- `/api/health`: ping MongoDB.

## 16. Kiểm tra hiện tại

- Dashboard inline JS, dashboard.js, meetings JS, Google workspace JS, documents JS đã parse thành công bằng Node.
- Python/pytest chưa chạy trong environment hiện tại.
- Test cũ expect Admin truy cập nghiệp vụ và dashboard href cũ; cần cập nhật.
- Middleware Admin edit/delete đã đồng bộ 403 nghiệp vụ.
- OAuth login đã insert auth_sessions.
- Gemini/SMTP configured-only status đã phân biệt configured/active.
- Google Workspace Calendar/Drive API chưa chặn Admin trực tiếp.
- Department delete còn race count → delete.
