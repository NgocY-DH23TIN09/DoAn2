# Phân tích chức năng hệ thống NexusOffice

## 1. Tổng quan

NexusOffice là ứng dụng văn phòng số nội bộ, tập trung các nghiệp vụ quản lý nhân sự, văn bản, công việc, lịch làm việc, cuộc họp và trình ký. Hệ thống có trợ lý AI để phân tích/tóm tắt tài liệu và hỏi đáp dựa trên nội dung tài liệu; đồng thời có thể kết nối Google Calendar và Google Drive.

Đây là ứng dụng web dạng client-server:

- **Backend:** Python, FastAPI; cung cấp giao diện HTML/Jinja và API JSON.
- **Frontend:** HTML, CSS, JavaScript thuần trong `frontend/`.
- **Cơ sở dữ liệu:** MongoDB; lưu người dùng và dữ liệu nghiệp vụ.
- **Lưu tệp:** Google Drive cho thư viện tài liệu mới; dữ liệu cũ có thể còn tham chiếu tệp cục bộ.
- **AI:** Google Gemini nếu có cấu hình API key; một số luồng có quy tắc/tóm tắt dự phòng khi Gemini không khả dụng.

## 2. Các nhóm người dùng và quyền

Hệ thống có ba vai trò chính:

| Vai trò | Chức năng tổng quát |
| --- | --- |
| **Admin** | Quản trị tài khoản, phân quyền nhân viên, phòng ban, cấu hình hệ thống và xem nhật ký kiểm toán. Không dùng các nghiệp vụ thường ngày; có một số quyền đặc biệt như kích hoạt kho tài liệu hoặc xóa tài liệu. |
| **Manager** | Có quyền nghiệp vụ đầy đủ: văn bản, trình ký, nhân sự, công việc, lịch, cuộc họp, báo cáo và trợ lý. Có thể tạo tài khoản Employee. |
| **Employee** | Chỉ truy cập các phân hệ và thao tác được cấp. Quyền có thể đặt theo vai trò mặc định hoặc ghi đè riêng từng nhân viên. Nhân viên chủ yếu xem tài liệu/công việc được phân quyền và cập nhật công việc của mình. |

Các quyền thao tác gồm xem, thêm, sửa và xóa. Backend kiểm tra JWT, vai trò và quyền phân hệ; không chỉ dựa vào việc ẩn/hiện nút trên giao diện.

## 3. Chức năng nghiệp vụ

### 3.1. Tài khoản và phiên đăng nhập

- Đăng ký tài khoản Employee, đăng nhập bằng tên đăng nhập/email/số điện thoại và mật khẩu.
- Cấp access token JWT; hỗ trợ đăng xuất, xem phiên đang hoạt động, thu hồi một phiên hoặc tất cả phiên.
- Đổi mật khẩu; đặt lại mật khẩu qua token gửi email nếu máy chủ SMTP được cấu hình.
- Có thể cấu hình đăng nhập OAuth Google hoặc Microsoft. Tài khoản OAuth mới được tạo với vai trò Employee; email đã gắn với tài khoản khác không tự động hợp nhất.
- Mật khẩu được băm; tài khoản bị khóa không thể đăng nhập hoặc tiếp tục sử dụng API.

### 3.2. Quản lý nhân sự và phòng ban

- Admin/Manager tìm kiếm, lọc và xem danh sách nhân viên.
- Tạo tài khoản nhân viên với họ tên, email, số điện thoại, chức vụ, phòng ban, vai trò và mật khẩu ban đầu.
- Admin có thể cập nhật thông tin, trạng thái hoạt động, vai trò và mật khẩu; đổi mật khẩu sẽ thu hồi các phiên đăng nhập hiện có.
- Quản lý danh mục phòng ban: xem, thêm, sửa và xóa (thao tác thay đổi danh mục giới hạn cho Admin).
- Phân quyền phân hệ cho từng Employee; Admin/Manager không được chỉnh quyền nghiệp vụ qua cơ chế này.

### 3.3. Quản lý văn bản và thư viện tài liệu

- Tạo hồ sơ văn bản với tiêu đề, số hiệu, loại, nội dung và tệp đính kèm.
- Danh sách hỗ trợ tìm kiếm nội dung/tên/số hiệu, lọc trạng thái và phân trang.
- Tải tệp PDF, DOCX, TXT, Markdown, CSV, JPG/JPEG hoặc PNG; giới hạn 10 MB.
- Đọc nội dung từ PDF/DOCX/văn bản/ảnh. PDF scan và ảnh dùng OCR tiếng Việt/Anh khi đã cài cấu hình Tesseract tương ứng; kết quả có thông tin phương pháp, số trang OCR và cảnh báo trích xuất.
- Phân tích loại tài liệu, chủ đề, tóm tắt và các trường nhận diện văn bản. Gemini được dùng khi có API key; nếu không, dùng quy tắc dự phòng.
- Với thao tác tải lên thư viện, hệ thống trả thông tin nhận diện để người dùng kiểm tra trước. Chỉ khi xác nhận mới lưu; tên chuẩn gồm số thứ tự, mã loại, đơn vị ban hành và tên tài liệu. Nếu thiếu căn cứ, hệ thống không tự bịa thành phần tên.
- Tệp mới của thư viện được lưu trên Google Drive. MongoDB lưu metadata, nội dung trích xuất, kết quả phân tích và tham chiếu tệp. Có thể xem/tải tệp và xem trước bố cục DOCX.
- Văn bản có luồng trạng thái chờ duyệt, đã duyệt hoặc từ chối. Manager/Admin xử lý phê duyệt; người tạo có thể sửa văn bản theo các điều kiện quyền của API.
- Hỗ trợ đọc lại/phân tích lại tệp Drive đang chờ duyệt. Xóa tài liệu có thể đưa tệp Drive vào thùng rác hoặc xóa tệp cục bộ tương ứng.
- Có API trạng thái kho và thao tác kích hoạt thư viện tài liệu dùng Drive.

### 3.4. Trình ký và phê duyệt

- Tạo phiếu theo loại nghỉ phép, chi phí, văn bản hoặc mua sắm; nhập nội dung, số tiền và người duyệt.
- Danh sách phiếu có tìm kiếm, lọc trạng thái, người yêu cầu/người duyệt và lịch sử xử lý.
- Người được chỉ định có thể duyệt hoặc từ chối, kèm ý kiến; thao tác được ghi vào lịch sử và nhật ký kiểm toán.
- Có thể cấu hình phê duyệt một hoặc hai cấp. Ở chế độ hai cấp, người duyệt cấp hai chỉ xử lý sau khi cấp một duyệt; từ chối kết thúc luồng.

### 3.5. Quản lý công việc

- Tạo công việc, mô tả, người được giao, mức ưu tiên và hạn hoàn thành.
- Lọc theo trạng thái/từ khóa, phân trang và cập nhật thông tin hoặc trạng thái (`todo`, `in_progress`, `done`).
- Employee chỉ thấy công việc được giao cho mình và chỉ cập nhật công việc của mình; Manager có quyền quản lý nghiệp vụ đầy đủ.
- Công việc có thể được tạo trực tiếp từ một đầu việc trong biên bản họp, gắn liên kết nguồn biên bản.

### 3.6. Lịch làm việc

- Tạo, sửa, xóa và tìm kiếm lịch.
- Phạm vi lịch gồm cá nhân, phòng ban và toàn công ty. Nhân viên xem lịch cá nhân, lịch phòng ban của mình và lịch công ty; Admin/Manager có thể tạo lịch phạm vi rộng hơn.
- Hệ thống chuẩn hóa thời gian lưu về UTC; giờ nhập không có múi giờ được hiểu là giờ Việt Nam (UTC+7).

### 3.7. Cuộc họp thông minh

- Tạo biên bản từ chủ đề, ngày họp, người tham dự và ghi chú thô.
- AI tóm tắt ghi chú; bộ quy tắc dựa trên từ khóa tách các dòng có thể là đầu việc.
- Lưu, tìm kiếm, sửa và xóa biên bản; xuất biên bản ra DOCX.
- Chuyển đầu việc đã trích xuất thành công việc, chọn nhân viên nhận và hạn hoàn thành.
- Có thể kết nối Google Calendar và tạo sự kiện Google Meet trong tương lai, trả về liên kết tham gia khi Google cấp.

### 3.8. Google Calendar và Google Drive

- Trang Google Workspace cho phép mỗi tài khoản NexusOffice cấu hình OAuth Google riêng, xem trạng thái kết nối, kết nối/ngắt kết nối và chọn lại tài khoản Google đã lưu.
- Sau khi kết nối, có thể xem các sự kiện Calendar sắp tới, duyệt tệp Drive mà ứng dụng được cấp quyền và tải tệp lên Drive (tối đa 20 MB).
- Kho thư viện tài liệu là luồng riêng sử dụng Drive làm nơi lưu tệp nghiệp vụ; cần tài khoản Google được cấu hình và quyền phù hợp.
- Có cả luồng Calendar cũ dùng `credentials.json` và token cục bộ trong `google_tokens/`. Khi triển khai cần phân biệt luồng cũ này với cấu hình OAuth Workspace riêng trên giao diện.
- OAuth Google/Microsoft dùng cho **đăng nhập** là luồng khác với OAuth Google Workspace dùng cho Calendar/Drive.

### 3.9. Trợ lý AI và hỏi đáp tài liệu

- Tóm tắt tài liệu đã có nội dung trích xuất; kết quả có thể được lưu lại trên hồ sơ.
- Phân tích/đề xuất tên và nhóm tài liệu để người có quyền xem xét.
- Hỏi đáp trên toàn bộ hoặc danh sách tài liệu được chọn. Backend tìm đoạn liên quan theo từ khóa, xếp hạng tối đa năm nguồn và trả trích dẫn để đối chiếu.
- Tìm kiếm giới hạn ở tối đa 500 tài liệu mới nhất mỗi lượt; phản hồi cảnh báo khi phạm vi bị giới hạn.
- Khi Gemini không được cấu hình hoặc không thể trả lời, hệ thống có thể trả tóm tắt dự phòng hoặc các đoạn nguồn thay cho câu trả lời tổng hợp.
- Trạng thái tích hợp cho biết MongoDB và Gemini có sẵn hay không. Lịch sử tương tác AI được lưu trong MongoDB và có thể chứa văn bản tài liệu/câu hỏi.

### 3.10. Báo cáo, cấu hình và kiểm toán

- Dashboard báo cáo tổng số nhân viên, văn bản, trạng thái duyệt, công việc, tỷ lệ hoàn thành, phiếu trình ký, cuộc họp, lịch và phân bổ nhân viên theo phòng ban.
- Xuất báo cáo CSV hoặc XLSX.
- Cấu hình tên tổ chức, ngôn ngữ, giao diện sáng/tối, tự động tóm tắt AI, phê duyệt hai cấp và quyền phân hệ.
- Nhật ký kiểm toán ghi các thao tác quan trọng như tạo/sửa/xóa nhân viên, văn bản, công việc, lịch, phiếu duyệt và cuộc họp.
- Một số tùy chọn giao diện (ví dụ theme/ngôn ngữ) được lưu trong trình duyệt; thiết lập tổ chức và quyền hệ thống được lưu trong MongoDB.

## 4. Luồng sử dụng tiêu biểu

### Nạp và duyệt văn bản

1. Người dùng mở Thư viện tài liệu, chọn tệp hợp lệ.
2. Backend đọc nội dung/OCR và phân tích tên, loại, nhóm, số hiệu; gọi Gemini nếu đã cấu hình.
3. Giao diện hiển thị đề xuất để người dùng kiểm tra và xác nhận.
4. Tệp được lưu vào thư mục Drive của thư viện; metadata và nội dung trích xuất được ghi vào MongoDB.
5. Văn bản ở trạng thái chờ duyệt; Manager/Admin duyệt hoặc từ chối.
6. Người dùng có quyền tìm kiếm, xem nội dung, tải tệp và dùng trợ lý hỏi đáp.

### Từ cuộc họp đến công việc

1. Người dùng nhập ghi chú cuộc họp, chủ đề, ngày và thành phần.
2. Hệ thống tóm tắt, tách các dòng có từ khóa biểu thị nhiệm vụ và lưu biên bản.
3. Người dùng chọn đầu việc, người nhận và hạn để tạo công việc liên kết với biên bản.
4. Người nhận cập nhật trạng thái công việc; báo cáo tổng hợp tiến độ.

### Trình ký

1. Người yêu cầu tạo phiếu và chọn một hoặc hai người duyệt tùy cấu hình.
2. Phiếu ở trạng thái chờ; người duyệt đúng lượt chấp thuận hoặc từ chối, có thể ghi ý kiến.
3. Lịch sử và nhật ký kiểm toán lưu lại quá trình xử lý.

## 5. Cấu trúc dữ liệu và kỹ thuật

Các collection chính gồm `users`, `departments`, `documents`, `tasks`, `meetings`, `schedules`, `approval_workflows`, `system_settings`, `google_workspace_connections`, `oauth_login_states`, `ai_interactions`, `audit_logs`, `auth_sessions` và `password_reset_tokens`.

ID nghiệp vụ thường là MongoDB ObjectId; API trả về dạng chuỗi. Các quan hệ giữa người tạo, người được giao, người duyệt và chủ sở hữu thường được ứng dụng quản lý bằng ID dạng chuỗi, không phải khóa ngoại tự động.

Ứng dụng chính khởi tạo kiểm tra kết nối, chỉ mục MongoDB và dữ liệu seed khi bắt đầu chạy. `GET /api/health` kiểm tra khả năng ping MongoDB; `/demo` là giao diện minh họa mô phỏng, không phải dữ liệu nghiệp vụ được lưu thật.

Các trang giao diện chính:

- `/login`: đăng nhập, đăng ký và hỗ trợ quên mật khẩu.
- `/dashboard`: tổng quan, lịch, quy trình văn bản/trình ký, nhân sự, báo cáo, cấu hình và khung trợ lý.
- `/documents`: thư viện tài liệu và Wiki AI.
- `/tasks`: quản lý công việc.
- `/meetings`: biên bản, đầu việc và tạo Google Meet.
- `/google-workspace`: kết nối, Calendar và Drive.
- `/demo`: bản demo tách biệt.

## 6. Điều kiện triển khai và giới hạn cần biết

- Cần Python 3.10+, MongoDB và các gói trong `requirements.txt`; thiếu `MONGODB_URI` thì backend chính không khởi tạo.
- `SECRET_KEY` phải là chuỗi ngẫu nhiên tối thiểu 32 ký tự. Môi trường production cần đặt `APP_ENV=production` và mật khẩu khởi tạo Admin hợp lệ.
- Gemini API key là tùy chọn; tên model đọc từ `GEMINI_MODEL` (mặc định trong mã là `gemini-3.5-flash-lite`). Khi không có key, các luồng có hỗ trợ dự phòng không tương đương đầy đủ với mô hình sinh.
- OCR scan cần Tesseract cùng `vie.traineddata` và `eng.traineddata`; mỗi lượt OCR PDF xử lý tối đa 20 trang ảnh.
- Thư viện tài liệu Drive cần OAuth/API Google và quyền truy cập hợp lệ. Dữ liệu MongoDB sao lưu riêng không bao gồm nội dung tệp đang nằm trên Drive.
- Tải tệp thư viện giới hạn 10 MB; tải tệp Drive thông thường giới hạn 20 MB. Hỏi đáp chỉ quét tối đa 500 hồ sơ mới nhất mỗi lượt.
- Trợ lý AI và lịch sử có thể xử lý/lưu nội dung tài liệu nhạy cảm; cần bảo vệ database, biến môi trường, cấu hình OAuth và token.
- Bản demo và cấu hình tài khoản mẫu chỉ phù hợp kiểm thử cục bộ; cần thay mật khẩu mẫu và cấu hình secret phù hợp trước khi triển khai.

## 7. Kết luận

NexusOffice là hệ thống quản trị công việc văn phòng tích hợp trên một giao diện, với các luồng cốt lõi là quản lý văn bản và trình ký, phân công công việc, lập biên bản họp, quản lý lịch và nhân sự. Giá trị AI nằm ở khâu trích xuất/OCR, phân loại/tóm tắt văn bản, nhận diện đầu việc và hỏi đáp có nguồn dẫn. Google Drive/Calendar mở rộng lưu trữ và điều phối lịch, nhưng cần cấu hình OAuth riêng. Các chức năng nghiệp vụ dùng dữ liệu MongoDB; vì vậy trạng thái cấu hình database, quyền người dùng và kết nối tích hợp là điều kiện vận hành quan trọng.
