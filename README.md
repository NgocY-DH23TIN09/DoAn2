# Văn phòng số

Ứng dụng quản lý văn bản, công việc và biên bản họp; tích hợp tóm tắt và hỏi đáp tài liệu bằng Gemini.
# Sinh viên thực hiện
 - Võ Thị Ngọc Ý - 237258
 - Lớp: DH23TIN09
 - Khoa: Công nghệ thông tin
 - Trường Công nghệ số và trí tuệ nhân tạo- Trường Đại học Nam Cần Thơ
 
## DEMO
  - Link demo: https://doan2s.onrender.com
  - Tài khoản Quản trị viên:admin/Admin@1234567
  - Tài khoản quản lý: manager/ Manager@123
    ## CHÚ Ý: dựa án có chức năng khá nhiều nên chạy rất chậm vì vậy khi test mọi người nên lưu ý nha.
    
    ## LƯU Ý NHỎ:  Mọi người nên vào admin và xem có kết nối với google Workspase chưa rồi hả vào manager sửa dụng để test đc chức năng tài liệu và phòng họp. Nếu mọi người vào manager chức năng tài liệu mà thấy chưa kết nối được với google và mọi người vào google driver & lịch nếu thấy đã kết nối nhưng vẫn không test được chức năng tài liệu thì quay lại Admin kiểm tra lại Google Drive & Kho tài liệu bấm google Workspase xem đã kết nối chưa nha.

## Yêu cầu

- Python 3.10 trở lên
- MongoDB bắt buộc để lưu tài khoản, văn bản, công việc và biên bản họp
- Gemini API key tùy chọn; khi chưa cấu hình key, ứng dụng dùng tóm tắt dự phòng
- Để đọc PDF scan và ảnh bằng OCR tiếng Việt, đặt `vie.traineddata` và `eng.traineddata` từ [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) vào cùng một thư mục rồi khai báo đường dẫn đó qua `OCR_TESSDATA_DIR` trong `.env`. Thư viện `tesserocr` dùng các mô hình này để nhận dạng trên máy.

## Cài đặt và chạy trên Windows

```powershell
py -3 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Mở `.env`, đặt `SECRET_KEY` ngẫu nhiên dài tối thiểu 32 ký tự và cấu hình `MONGODB_URI`/`MONGODB_DATABASE`. Gemini API key là tùy chọn. Không đưa `.env`, thông tin đăng nhập MongoDB, Gemini key hoặc `credentials.json` lên Git.

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Mở `http://127.0.0.1:8000`. Giao diện đăng nhập ở `/login`; các API quản lý yêu cầu Bearer token. Trong môi trường phát triển mới, tài khoản mẫu là `admin / Admin@123`. Với `APP_ENV=production`, đặt `ADMIN_INITIAL_PASSWORD` riêng tư dài ít nhất 12 ký tự, không chứa `replace_with`, để tạo admin. Nếu database hiện có vẫn dùng mật khẩu mẫu, ứng dụng thay bằng mật khẩu này khi khởi động; nếu thiếu cấu hình hợp lệ, ứng dụng từ chối khởi động. Mật khẩu admin đã đổi khỏi mẫu sẽ được giữ nguyên.

Khi triển khai trên Render, vào service → **Environment**, đặt `SECRET_KEY` là chuỗi ngẫu nhiên dài ít nhất 32 ký tự (không chứa `replace_with`) cùng `APP_ENV=production` và `ADMIN_INITIAL_PASSWORD` như trên. Có thể tạo giá trị bằng `openssl rand -base64 48` trên máy đã cài OpenSSL; chỉ đặt kết quả trong Environment của Render, không commit nó vào mã nguồn hay `.env.example`. Đưa phiên bản code mới lên nhánh triển khai rồi chọn **Save, rebuild, and deploy** để áp dụng. Chỉnh `.env` trên máy cá nhân không tự cập nhật biến môi trường của Render. Sau khi chuyển đổi mật khẩu mẫu thành công, đăng nhập bằng `admin` và mật khẩu đã cấu hình; có thể gỡ `ADMIN_INITIAL_PASSWORD` nếu không cần khởi tạo admin nữa.

## Tài khoản demo để thầy cô/giảng viên kiểm thử

Các tài khoản dưới đây dùng cho buổi demo cục bộ khi dữ liệu seed đã được áp dụng:

| Vai trò | Tên đăng nhập | Mật khẩu demo | Phạm vi sử dụng |
| --- | --- | --- | --- |
| Admin | `admin` | `Admin@1234567` | Quản trị tài khoản và phân quyền; không sử dụng chức năng nghiệp vụ |
| Manager | `manager` | `Manager@123` | Sử dụng toàn bộ chức năng nghiệp vụ và cấp quyền cho Employee |
| Employee | Do Admin/Manager tạo trong mục Quản lý nhân viên | Mật khẩu do người tạo tài khoản thiết lập | Chỉ sử dụng các chức năng Manager đã cấp |

Sau đăng nhập:

- Admin được điều hướng đến khu vực quản trị tài khoản/phân quyền và không truy cập các API nghiệp vụ.
- Manager được điều hướng đến giao diện quản lý nghiệp vụ.
- Employee chỉ nhìn thấy và sử dụng các chức năng đã được cấp.

Để đảm bảo mật khẩu demo được đặt lại khi khởi động (chỉ nên dùng môi trường demo), có thể cấu hình:

```dotenv
DEMO_RESET_PASSWORDS=true
```

Seed sẽ đặt lại mật khẩu Admin theo `ADMIN_INITIAL_PASSWORD` (nếu chưa đặt trong môi trường phát triển thì dùng `Admin@1234567`) và đặt lại mật khẩu Manager theo `MANAGER_INITIAL_PASSWORD` (mặc định `Manager@123`). Có thể đổi tên Manager bằng `MANAGER_USERNAME`, mặc định là `manager`.

Sau buổi demo, nên đặt `DEMO_RESET_PASSWORDS=false` hoặc xóa biến này và đổi mật khẩu tài khoản quản trị. Không đưa mật khẩu thực hoặc tài khoản Admin không cần thiết cho người trình diễn.

## Chức năng chính

- Đăng ký, đăng nhập JWT và phân quyền duyệt văn bản.
- Tạo văn bản, tải tệp PDF/DOCX/TXT/MD/CSV/JPG/PNG (tối đa 10 MB), trích xuất nội dung và tải tệp qua API đã xác thực.
- Tự động nhận dạng thông tin văn bản, đặt tên theo mẫu `Số thứ tự-Loại văn bản-Đơn vị ban hành-Tên tài liệu.ext` và lưu lên Google Drive.
- Giao việc, lọc trạng thái và cập nhật tiến độ.
- Tạo biên bản họp và trích xuất đầu việc.
- Liên kết tài khoản Google để xem lịch, tạo sự kiện Google Meet và tải tệp lên Drive.
- Tóm tắt, phân loại và hỏi đáp tài liệu bằng trợ lý AI.
- MongoDB lưu tài khoản, văn bản, công việc và biên bản họp. API trả ObjectId dưới dạng chuỗi trong trường `id`.

## Mô tả dữ liệu

Hệ thống sử dụng MongoDB để lưu dữ liệu nghiệp vụ. `MONGODB_URI` xác định máy chủ kết nối, còn `MONGODB_DATABASE` xác định tên database. Nên đặt rõ `MONGODB_DATABASE` để dữ liệu nghiệp vụ và lịch sử AI cùng nằm trong database mong muốn. Các trường bên dưới là trường tiêu biểu; một số chỉ xuất hiện khi sử dụng chức năng tương ứng.

### Các collection

| Collection | Nội dung lưu trữ | Trường dữ liệu chính |
| --- | --- | --- |
| `users` | Tài khoản và hồ sơ nhân viên; vai trò `admin`, `manager`, `employee`. | `username`, `email`, `full_name`, `password_hash`, `role`, `phone`, `position`, `company`, `department`, `is_active` |
| `departments` | Danh mục phòng ban. | `name`, `description` |
| `documents` | Văn bản, nội dung trích xuất, kết quả AI và thông tin tệp đính kèm. | `title`, `doc_number`, `doc_type`, `content`, `category`, `status`, `creator_id`, `approver_id`, `ai_summary`, `drive_file`, `file_path`, `created_at` |
| `tasks` | Công việc được giao cho nhân viên. | `title`, `description`, `priority`, `status`, `deadline`, `creator_id`, `assignee_id`, `created_at` |
| `meetings` | Ghi chú, biên bản và đầu việc rút ra từ cuộc họp. | `title`, `meeting_date`, `participants`, `raw_notes`, `ai_summary`, `action_items`, `standard_filename`, `created_at` |
| `schedules` | Lịch làm việc cá nhân, phòng ban hoặc toàn công ty. | `title`, `description`, `start_time`, `end_time`, `location`, `scope`, `department`, `owner_id`, `owner_name` |
| `approval_workflows` | Phiếu trình ký nghỉ phép, chi phí, văn bản hoặc mua sắm; lưu lịch sử xử lý trong cùng bản ghi. | `code`, `title`, `request_type`, `content`, `amount`, `requester_id`, `approver_id`, `status`, `history`, `created_at`, `decided_at` |
| `system_settings` | Cấu hình tổ chức, giao diện, phân quyền và liên kết kho tài liệu Drive. | Bản ghi `global_config` chứa `organization_name`, `language`, `theme`, `ai_auto_summarize`, `permissions`; các bản ghi kho Drive chứa `owner_user_id`, `owner_email`, `client_id`, `folder_id`, `folder_name`, `ready`. |
| `google_workspace_connections` | Cấu hình OAuth Google dùng chung, kết nối Google riêng của từng người dùng và trạng thái chờ cấp quyền. | Client ID, Client Secret đã mã hóa, redirect URI, thông tin tài khoản Google, thông tin xác thực đã mã hóa và `pending`. |
| `oauth_login_states` | Trạng thái tạm phục vụ đăng nhập OAuth và kiểm tra phiên đăng nhập. | `_id` là giá trị băm của state; `provider`, `client_id`, `redirect_uri`, `binding`, `verifier`, `expires_at`. |
| `ai_interactions` | Lịch sử tóm tắt, phân tích và hỏi đáp với trợ lý AI. | `action`, `document_id`, `input_text`, `output_text`, `created_at` |

Các database đã dùng phiên bản cũ có thể còn collection `internal_messages` và `internal_emails`. Phiên bản hiện tại không còn đọc hoặc ghi các collection này, và không xóa chúng hay dữ liệu bên trong khi khởi động.

### Quan hệ và quy ước dữ liệu

- Các bản ghi nghiệp vụ thường dùng `_id` kiểu MongoDB `ObjectId`. Khi trả qua API, ID được chuyển thành chuỗi trong trường `id`. Các collection cấu hình và trạng thái OAuth có thể dùng `_id` dạng chuỗi.
- `creator_id`, `assignee_id`, `approver_id`, `requester_id`, `owner_id`, `sender_id` và `recipient_id` tham chiếu đến tài khoản trong `users` bằng ID dạng chuỗi. Đây là liên kết do ứng dụng xử lý; MongoDB không tự áp dụng ràng buộc khóa ngoại hoặc xóa dây chuyền.
- `users.department` và `schedules.department` lưu tên phòng ban. `meetings.participants` lưu danh sách tên người tham dự; `action_items` lưu danh sách nội dung đầu việc, chưa tự tạo bản ghi trong `tasks`.
- Công việc dùng trạng thái `todo`, `in_progress`, `done` và mức ưu tiên `low`, `medium`, `high`. Văn bản và phiếu trình ký dùng trạng thái `pending`, `approved`, `rejected`. Lịch dùng phạm vi `personal`, `department`, `company`.
- Thời điểm tạo và lịch làm việc được xử lý theo UTC; API thường trả chuỗi ISO 8601. Giờ lịch nhập thiếu múi giờ được hiểu là giờ Việt Nam (UTC+7). Riêng `meeting_date` là chuỗi ngày họp, còn `history` của phiếu trình ký lưu thời điểm thao tác dưới dạng chuỗi ISO 8601.

### Lưu tệp và bảo vệ thông tin

Tệp tài liệu mới được lưu trong thư viện Google Drive. MongoDB lưu nội dung trích xuất, tóm tắt, phân loại, thông tin OCR và metadata của tệp trong `drive_file`, gồm ID tệp, tên, loại MIME, thư mục và tài khoản sở hữu kho. Tệp cũ có thể còn nằm trong `uploads/` và được tham chiếu bằng `file_path`. Sao lưu MongoDB cần đi kèm phương án giữ tệp Drive và tệp cục bộ đang được sử dụng để có thể khôi phục đầy đủ tài liệu.

Mật khẩu tài khoản được băm trước khi lưu vào `password_hash`. Token Google và Client Secret của luồng Google Workspace được mã hóa bằng khóa suy ra từ `SECRET_KEY`; luồng Calendar Desktop cũ lưu token riêng trong `google_tokens/`. Lịch sử AI có thể chứa nội dung tài liệu và câu hỏi người dùng, vì vậy cần bảo vệ database cùng các tệp cấu hình và token.

### Chỉ mục và dữ liệu khởi tạo

Khi ứng dụng khởi động, `ensure_database_schema()` tạo chỉ mục duy nhất cho `users.username`, `users.email`, `documents.doc_number`; chỉ mục duy nhất có điều kiện cho số điện thoại, định danh OAuth và mã phiếu trình ký. Các chỉ mục theo thời gian, người sở hữu, kênh tin nhắn và trạng thái hỗ trợ truy vấn danh sách. `oauth_login_states.expires_at` có chỉ mục TTL để MongoDB tự dọn trạng thái đăng nhập đã hết hạn.

`seed_data()` tạo tài khoản `admin` nếu chưa tồn tại và xử lý mật khẩu mẫu theo cấu hình môi trường như phần cài đặt. Danh mục năm phòng ban mặc định được tạo khi gọi API danh sách phòng ban nếu collection còn trống. Các collection nghiệp vụ còn lại nhận dữ liệu khi người dùng thao tác; dữ liệu mô phỏng trên trang `/demo` không phải dữ liệu nghiệp vụ được seed vào MongoDB.

## Kiểm tra cấu hình và kiểm thử

- `GET /api/health`: kiểm tra kết nối database.
- `GET /api/v1/assistant/integrations`: trạng thái MongoDB và Gemini.
- Chạy test với MongoDB cục bộ tại `127.0.0.1:27028`: `.\venv\Scripts\python.exe -m pytest -q`. Nếu MongoDB chạy ở cổng khác, đặt `TEST_MONGODB_URI` (ví dụ: `$env:TEST_MONGODB_URI='mongodb://127.0.0.1:27017/'`) trước khi chạy. Mỗi lần chạy tạo một database ngẫu nhiên có tiền tố `nexusoffice_test_` và dọn database đó khi kết thúc.
- Index và dữ liệu khởi tạo được thiết lập khi ứng dụng chạy lifespan, sau khi kết nối MongoDB.
- Lịch làm việc nhập theo giờ Việt Nam. API lưu và trả UTC có offset. Phiếu trình ký hiện hỗ trợ một cấp duyệt.
- Trang [demo](/demo) dùng dữ liệu và chatbot mô phỏng, mở được không cần đăng nhập bằng liên kết **Xem bản demo trên máy tính và điện thoại** ở trang đăng nhập. Trên điện thoại và máy tính bảng, dùng nút **☰** để mở menu; trợ lý AI mở thành khung riêng, còn bảng dữ liệu hỗ trợ cuộn ngang. Giao diện làm việc chính mở tại `/dashboard` sau khi đăng nhập.

## Kết nối Google Lịch và Google Drive

Nút **Đăng nhập bằng Google** ở trang đăng nhập đọc `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` và `GOOGLE_REDIRECT_URI` từ môi trường máy chủ. Dùng OAuth client loại **Web application** và đăng ký callback `http://127.0.0.1:8000/api/auth/google/callback` khi chạy local; trên Render, đặt callback bằng địa chỉ website cộng với `/api/auth/google/callback`. Client ID và Client Secret phải được sao chép từ cùng một client đang tồn tại trong Google Cloud. Đây là cấu hình riêng với kết nối Google Lịch & Drive bên dưới, dùng callback `/auth/google/callback` và cấu hình lưu từ giao diện.

1. Trong [Google Cloud Console](https://console.cloud.google.com/), tạo hoặc chọn project rồi bật [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) và [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com).
2. Trong **Google Auth Platform**, cấu hình **Branding**, **Audience** và **Data Access**. Nếu chỉ dùng tài khoản của người tạo một project mới, Google có [Personal mode](https://support.google.com/cloud/answer/15544987#personal-mode). Nếu dùng **External / Testing**, thêm địa chỉ Google muốn kết nối vào **Test users**. Ứng dụng yêu cầu `openid`, `https://www.googleapis.com/auth/userinfo.email`, `https://www.googleapis.com/auth/calendar.events.owned` và `https://www.googleapis.com/auth/drive.file`.
3. Trong [Clients](https://console.cloud.google.com/auth/clients), tạo OAuth client loại **Web application**. Thêm **Authorized redirect URI** bằng địa chỉ ứng dụng cộng với `/auth/google/callback`. Ví dụ với cổng `8000`, URI là `http://127.0.0.1:8000/auth/google/callback`. Dùng đúng máy chủ và cổng đã đăng ký khi mở NexusOffice.
4. Mỗi người dùng NexusOffice mở **Google Lịch & Drive**, mở phần **Cấu hình Google Cloud riêng của bạn**, sao chép **Authorized redirect URI** vào OAuth client trong Google Cloud, sau đó tải JSON OAuth Web lên hoặc nhập **Client ID** và **Client Secret**. Chọn **Lưu Cloud riêng của tôi**. NexusOffice mã hóa Client Secret và lưu riêng theo tài khoản NexusOffice. Các project Cloud khác nhau có thể cùng đăng ký callback này.
5. Chọn **Kết nối Google**, chọn tài khoản muốn dùng và cấp đủ các quyền. Trang kết nối hiển thị email đang dùng và các sự kiện sắp tới trên lịch chính. Tạo sự kiện có link Meet từ **Phòng họp**. Ở mục Drive, có thể tải tệp tối đa 10 MB và mở các tệp mà Google cấp cho NexusOffice qua `drive.file`. Nút **Mở toàn bộ Drive trên Google** dẫn đến giao diện Drive.

NexusOffice mã hóa Client Secret và token của từng tài khoản trước khi ghi vào MongoDB. Mỗi tài khoản NexusOffice có cấu hình OAuth riêng; khi thay `SECRET_KEY`, người dùng cần nhập lại Client Secret và liên kết Google lại. **Ngắt liên kết** xóa quyền truy cập đang dùng trong NexusOffice, đồng thời giữ email trong danh sách **Tài khoản Google đã lưu** và giữ cấu hình OAuth riêng. Lần sau chọn **Kết nối tài khoản này** để mở Google với tài khoản đã chọn, không cần nhập lại Client ID hay Client Secret. Danh sách được lưu riêng theo người dùng NexusOffice và OAuth client, nên vẫn còn sau khi tải lại trang hoặc khởi động lại máy chủ. Mỗi người dùng có một tài khoản Google đang hoạt động tại một thời điểm; Google có thể yêu cầu xác nhận lại quyền khi kết nối. Tài khoản chỉ được ghi nhớ sau khi cấp quyền thành công. Có thể thu hồi quyền đã cấp trong [trang quản lý kết nối của tài khoản Google](https://myaccount.google.com/connections). Với OAuth External ở chế độ Testing, Google có thể yêu cầu kết nối lại sau bảy ngày. Giữ JSON OAuth và `.env` riêng tư.

Nếu tài khoản NexusOffice chưa có cấu hình riêng, ứng dụng vẫn hỗ trợ cấu hình dùng chung cũ đã lưu hoặc đọc `google_workspace_credentials.json` trong thư mục dự án (có thể đổi bằng `GOOGLE_WORKSPACE_CLIENT_FILE`). Với cấu hình bằng tệp, có thể chỉ định URI qua `GOOGLE_WORKSPACE_REDIRECT_URI`. Nên lưu cấu hình riêng để mỗi người dùng dùng Cloud project của mình; khi đổi sang OAuth client khác, người dùng cần liên kết lại tài khoản Google.

## Kho thư viện tài liệu trên Google Drive

Sau khi liên kết Google, tài khoản quản trị viên mở **Thư viện tài liệu** và chọn **Dùng Drive làm kho tài liệu**. NexusOffice tạo thư mục `NexusOffice - Thư viện tài liệu` trên Drive của tài khoản đã chọn. Tài liệu mới từ thư viện hoặc mục Trình ký sẽ dùng kho này. Người dùng đọc và tải tệp theo quyền của thư viện NexusOffice. Nếu quyền Drive hết hạn, quản trị viên kết nối lại đúng tài khoản sở hữu kho.

Khi tải tệp, hệ thống trích xuất chữ và OCR PDF/ảnh tiếng Việt, sau đó dùng Gemini nếu có `GEMINI_API_KEY`. Với PDF và ảnh, Gemini nhận cả văn bản trích xuất lẫn bản gốc để không bỏ sót nội dung ở các trang scan. Gemini nhận diện số thứ tự, số hiệu, loại văn bản, đơn vị ban hành và tên tài liệu; nếu đủ bốn phần, tên lưu theo mẫu `Số thứ tự-Loại văn bản-Đơn vị ban hành-Tên tài liệu.ext`, ví dụ `01-QĐ-RAI-ĐH NCT-Thành lập hội đồng.pdf`. Mỗi tệp đều hiển thị bảng để kiểm tra và xác nhận trước khi lưu. Người dùng vẫn có thể xác nhận khi thiếu thông tin; khi đó hệ thống giữ tên tệp gốc, không tự tạo dữ liệu hoặc tên chuẩn thiếu thành phần. Số hiệu văn bản có thể để trống nếu bản gốc không có. Khi Gemini chưa sẵn sàng, hệ thống dùng quy tắc dự phòng nhưng vẫn yêu cầu xác nhận cho từng tệp.

NexusOffice tự tạo thư mục trên Google Drive cho nhóm mới và dùng chung thư mục khi tên nhóm tương đương sau khi bỏ khác biệt về dấu, hoa thường và khoảng trắng. Danh mục bên trái được tạo từ các nhóm trong thư viện. Hệ thống kiểm tra trùng tên và số hiệu trước khi lưu, đồng thời MongoDB bảo đảm tên quy chuẩn không bị lưu trùng khi có nhiều lượt tải đồng thời. Nội dung trích xuất, kết quả phân loại, thông tin nhận diện và chỉ mục tệp Drive được lưu trong MongoDB. Tệp đính kèm trước đây trong `uploads/` vẫn tải được qua thư viện.

Trang thư viện chỉ hiển thị tài liệu có tệp trên Google Drive. Danh sách kiểm tra ID tệp trực tiếp trên Drive khi tải trang hoặc chọn **Quét lại tệp từ Drive**. Khung kho hiển thị số tệp và thư mục thực tế trong thư mục thư viện Drive, tính cả các thư mục con và bỏ qua mục trong thùng rác. Tệp đã bị xóa hoặc chuyển vào thùng rác sẽ xóa bản ghi ứng dụng; tài liệu chưa lưu trên Drive được ẩn khỏi thư viện nhưng vẫn giữ nguyên trong cơ sở dữ liệu. Lỗi kết nối tạm thời không làm xóa tài liệu. Quản trị viên có thể xóa một tệp từ phần chi tiết; thao tác chuyển riêng tệp đó vào Thùng rác Drive, giữ thư mục và các tệp khác.

NexusOffice dùng OCR cho các trang PDF thiếu lớp chữ, tối đa 20 trang ảnh mỗi lượt. Tóm tắt dự phòng trích các nội dung chính từ văn bản nhận dạng được. Với tệp Drive đang chờ duyệt, quản trị viên hoặc quản lý có thể chọn **Đọc lại tệp trên Drive** để cập nhật tóm tắt, loại và nhóm. Tệp được đổi tên và chuyển nhóm theo cùng ID trên Drive, giữ nguyên dữ liệu PDF.

### Hướng dẫn kiểm thử Google Drive

Kiểm thử thật cần một tài khoản Google dùng thử, có quyền truy cập Drive API. Nên dùng môi trường local hoặc tài khoản Google chuyên để thử nghiệm, cùng một tệp không chứa dữ liệu nhạy cảm; tránh đổi cấu hình kho hoặc xóa tài liệu trong Drive đang dùng thật.

1. Hoàn tất cấu hình OAuth theo mục **Kết nối Google Lịch và Google Drive** ở trên. Dùng đúng callback URI hiển thị trong phần **Cấu hình Google Cloud riêng của bạn**; callback này kết thúc bằng `/auth/google/callback`, khác callback đăng nhập Google kết thúc bằng `/api/auth/google/callback`.
2. Đăng nhập NexusOffice bằng tài khoản có quyền **Văn bản**, mở **Google Lịch & Drive**, chọn **Kết nối Google** và cấp quyền. Xác nhận trang hiển thị đúng email Google cần thử. Nếu Drive API chưa bật trong Google Cloud, hãy bật trước khi kết nối lại.
3. Mở **Thư viện tài liệu** bằng tài khoản có quyền **Văn bản**. Nếu đây là môi trường thử mới và kho chưa được thiết lập, chọn **Dùng Drive làm kho tài liệu**. Thao tác này đặt tài khoản Google hiện đang kết nối làm chủ kho; không thực hiện trên môi trường thật nếu không định thay đổi tài khoản sở hữu kho.
4. Tải lên một tệp PDF/TXT nhỏ hơn 10 MB. Bảng nhận diện phải hiện trước khi lưu; kiểm tra thông tin và bấm **Xác nhận & tải lên**. Nếu AI nhận diện đủ bốn phần, tên lưu theo cấu trúc chuẩn; nếu thiếu, vẫn có thể xác nhận và tệp giữ tên gốc.
5. Kiểm tra tệp xuất hiện trong danh sách NexusOffice và trong thư mục `NexusOffice - Thư viện tài liệu` trên Google Drive. Mở hoặc tải tệp từ thư viện để xác nhận nội dung. Có thể tải lại cùng tên chuẩn để kiểm tra hệ thống báo trùng; chỉ thử xóa với tệp thử nghiệm và xác nhận tệp được chuyển vào Thùng rác Drive.

Nếu kết nối báo hết hạn, hãy kết nối lại đúng tài khoản Google đang sở hữu kho. Nếu kết nối thành công nhưng chưa tải được tệp, kiểm tra kho đã được bật ở bước 3 và quyền Drive đã được cấp. Tệp mới có thể nằm trong thư mục nhóm con trên Drive.

### Hướng dẫn kiểm thử Thư viện tài liệu & Wiki AI

Thực hiện trong `/documents` sau khi đăng nhập bằng tài khoản được cấp cả hai quyền **Văn bản** và **Trợ lý AI**, đồng thời kho Google Drive đã sẵn sàng. Không dùng trang `/demo` để kiểm tra vì trang đó dùng dữ liệu mô phỏng. Chuẩn bị một tài liệu thử không chứa thông tin nhạy cảm, có vài sự kiện cụ thể để đối chiếu câu trả lời.

1. **Nạp tài liệu:** tải lên PDF có lớp chữ, DOCX hoặc TXT nhỏ hơn 10 MB. Kiểm tra bảng nhận diện, bấm **Xác nhận & tải lên**, rồi chọn tài liệu trong danh sách. Thử một bản scan riêng nếu cần kiểm tra OCR; kết quả chi tiết cho biết số trang đã OCR. OCR tiếng Việt cần cấu hình `OCR_TESSDATA_DIR` với `vie.traineddata` và `eng.traineddata`.
2. **Kiểm tra nội dung và phân loại:** trong phần chi tiết, kiểm tra tên, danh mục, nội dung trích xuất và thông tin lưu trên Google Drive. Với tài liệu trên Drive, quản lý có thể dùng **Đọc lại tệp trên Drive** để chạy lại việc đọc và phân loại; kiểm tra tệp vẫn nằm trong cùng thư mục Drive.
3. **Kiểm tra tóm tắt:** bấm **Tạo tóm tắt AI** và so sánh kết quả với nội dung nguồn. Tải lại trang hoặc chọn lại tài liệu để xác nhận tóm tắt vẫn được lưu.
4. **Kiểm tra Wiki AI:** ở mục **Trợ lý hỏi đáp kho tài liệu**, hỏi một câu có đáp án rõ ràng trong tài liệu vừa nạp. Kết quả cần có trích dẫn nguồn; bấm tên nguồn để mở đúng tài liệu. Chọn tài liệu rồi bật **Chỉ hỏi tài liệu đang chọn** để kiểm tra phạm vi tìm kiếm chỉ giới hạn ở tài liệu đó.
5. **Kiểm tra câu hỏi không có căn cứ:** hỏi một nội dung không xuất hiện trong tài liệu. Hệ thống cần báo chưa tìm thấy căn cứ phù hợp, không đưa ra câu trả lời như thể đã được tài liệu xác nhận.

`GEMINI_API_KEY` cần có trên máy chủ nếu muốn kiểm tra câu trả lời và tóm tắt do Gemini tạo; khi chưa cấu hình, phần hỏi đáp vẫn có thể trả các đoạn nguồn ở chế độ trích dẫn. Nếu tài liệu không xuất hiện trong kết quả, kiểm tra tài liệu đã được xác nhận lưu, có nội dung trích xuất, và người dùng có đủ hai quyền **Văn bản** cùng **Trợ lý AI**.

### Luồng Google Calendar Desktop đã có

Đặt OAuth client file loại Desktop (`credentials.json`) ở thư mục dự án, bật Google Calendar API cho project Google Cloud và cấu hình OAuth consent screen. Mỗi người dùng đăng nhập vào ứng dụng rồi mở `/meetings`, chọn **Kết nối Google Calendar**; ứng dụng mở cửa sổ Google riêng để đăng nhập và cấp quyền Calendar. Cho phép cửa sổ bật lên nếu trình duyệt chặn popup. Sau khi cấp quyền, đóng cửa sổ xác nhận và quay lại ứng dụng; nút tạo sự kiện và link Meet sẽ được bật. Token được lưu riêng theo từng tài khoản ứng dụng trong `google_tokens/` (đã được ignore bởi Git). Thời gian cuộc họp dùng múi giờ `Asia/Ho_Chi_Minh`. Nếu màn hình đồng ý OAuth đang ở chế độ kiểm thử, thêm từng tài khoản Google vào danh sách test users. Không đưa `credentials.json` hoặc token trong `google_tokens/` lên Git hay gửi cho người khác.

## Cấu trúc mã nguồn

- `main.py`: khởi tạo ứng dụng FastAPI và các trang HTML.
- `backend/`: database, model, xác thực, seed và API router.
- `ai_assistant/`: trích xuất nội dung, tóm tắt và lưu lịch sử AI.
- `frontend/`: giao diện HTML/CSS/JavaScript.
- `tests/`: kiểm thử API và trợ lý AI.
 
