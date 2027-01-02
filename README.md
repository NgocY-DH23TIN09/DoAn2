# Văn phòng số
Là một hệ thống văn phòng số tích hợp trợ lý AI, nhằm số hóa các nghiệp vụ văn phòng như quản lý văn bản, giao việc, tổ chức cuộc họp, lập biên bản và trình ký. Điểm nổi bật của hệ thống là sử dụng Google Gemini để hỗ trợ đọc, phân loại, tóm tắt và hỏi đáp trên tài liệu, kết hợp OCR để xử lý các văn bản scan. Hệ thống còn tích hợp Google Drive và Google Calendar nhằm hỗ trợ lưu trữ và quản lý công việc tập trung."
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
<<<<<<< HEAD

=======
>>>>>>> a5c3ffe (Update NexusOffice)
## Chức năng chính

- Đăng nhập JWT, quản lý tài khoản, vai trò và phân quyền theo module.
- Quản lý văn bản: tải PDF/DOCX/TXT/MD/CSV/JPG/PNG, trích xuất nội dung, OCR, phân loại và lưu trữ trên Google Drive.
- Giao việc, cập nhật trạng thái, ưu tiên và hạn hoàn thành.
- Tạo biên bản họp, trích xuất đầu việc và tạo sự kiện Google Meet.
- Lịch làm việc cá nhân, phòng ban và toàn công ty.
- Phiếu trình ký/phê duyệt với lịch sử xử lý.
- Quản lý nhân viên, phòng ban, cấu hình tổ chức và quyền truy cập.
- Tóm tắt, phân loại và hỏi đáp tài liệu bằng Gemini; có chế độ dự phòng khi chưa cấu hình Gemini.
- Liên kết Google OAuth để dùng Google Calendar và Google Drive.
- Trang demo giao diện mở không cần đăng nhập tại `/demo`.

## Công nghệ sử dụng

- Backend: Python 3.10+, FastAPI, Uvicorn, Pydantic.
- Cơ sở dữ liệu: MongoDB, PyMongo.
- Xác thực: JWT, Argon2/Pwdlib.
- Giao diện: Jinja2, HTML/CSS/JavaScript.
- AI: Google Gemini API.
- Tài liệu/OCR: PyPDF, python-docx, Pillow, pytesseract/tesserocr.
- Google: Google Calendar API, Google Drive API, OAuth.
- Kiểm thử: pytest, httpx.

## Cấu trúc thư mục

```text
DoAn2/
├── main.py                  # FastAPI app chính, router và route giao diện
├── backend/
│   ├── database.py          # Kết nối MongoDB và collection
│   ├── security.py          # JWT, SECRET_KEY, băm mật khẩu
│   ├── seed.py              # Tạo tài khoản admin/manager ban đầu
│   ├── routers/             # API auth, documents, tasks, meetings...
│   └── schemas/             # Schema Pydantic
├── ai_assistant/            # Trích xuất, OCR, tóm tắt, lịch sử AI
├── frontend/
│   ├── templates/           # Trang login/dashboard/documents/tasks...
│   └── static/              # CSS và JavaScript
├── tests/                   # Test API và workflow
├── requirements.txt
├── .env.example
└── README.md
```

`backend/main.py` chỉ re-export `app` từ `main.py`; khi chạy ứng dụng, dùng `main:app` ở thư mục gốc dự án.

## Yêu cầu

- Python 3.10 trở lên.
- MongoDB cục bộ hoặc MongoDB Atlas.
- PowerShell trên Windows hoặc terminal tương đương.
- Tùy chọn: Gemini API key để dùng tóm tắt/hỏi đáp Gemini.
- Tùy chọn: Google OAuth để dùng Calendar/Drive.
- Tùy chọn: Tesseract/OCR tiếng Việt để đọc PDF scan và ảnh.

## Cài đặt trên Windows

```powershell
cd D:\DoAn2\DoAn2
py -3 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Mở `.env` và cấu hình tối thiểu:

```dotenv
SECRET_KEY=thay_bang_chuoi_ngau_nhien_dai_it_nhat_32_ky_tu
MONGODB_URI=mongodb://127.0.0.1:27017/
MONGODB_DATABASE=vanphongso
APP_ENV=development
```

`SECRET_KEY` bắt buộc và phải dài ít nhất 32 ký tự, không chứa `replace_with`.
`MONGODB_URI` bắt buộc; nếu dùng Atlas, thay bằng URI Atlas của bạn.
`MONGODB_DATABASE` mặc định là `vanphongso_db`.

Không commit `.env`, MongoDB credentials, Gemini key, Google client secret hoặc token OAuth.

## Chạy ứng dụng

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Mở:

- `http://127.0.0.1:8000/login` - đăng nhập.
- `http://127.0.0.1:8000/dashboard` - giao diện nghiệp vụ sau đăng nhập.
- `http://127.0.0.1:8000/demo` - trang demo không cần đăng nhập.
- `http://127.0.0.1:8000/docs` - tài liệu Swagger API.
- `http://127.0.0.1:8000/api/health` - kiểm tra kết nối MongoDB.

Khi ứng dụng khởi động, hệ thống kiểm tra MongoDB, tạo chỉ mục và seed tài khoản ban đầu.

## Tài khoản ban đầu

Trong môi trường development, seed tạo:

| Vai trò | Tên đăng nhập | Mật khẩu mặc định |
| --- | --- | --- |
| Admin | `admin` | `Admin@1234567` |
| Manager | `manager` | `Manager@123` |

Có thể đổi bằng biến môi trường:

```dotenv
ADMIN_INITIAL_PASSWORD=MatKhauAdminMoi_123
MANAGER_USERNAME=manager
MANAGER_INITIAL_PASSWORD=MatKhauManagerMoi_123
MANAGER_EMAIL=manager@example.com
```

Trong `APP_ENV=production`, `ADMIN_INITIAL_PASSWORD` bắt buộc dài ít nhất 12 ký tự và không chứa `replace_with`. Nếu admin hiện có vẫn dùng mật khẩu mặc định, ứng dụng thay bằng mật khẩu cấu hình.

Chỉ dùng `DEMO_RESET_PASSWORDS=true` trên môi trường demo. Khi bật, seed đặt lại mật khẩu admin/manager mỗi lần khởi động. Sau buổi demo, đặt `false` hoặc xóa biến này.

## Cấu hình tùy chọn

### Gemini

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
```

Nếu chưa có key, ứng dụng vẫn chạy nhưng phần AI dùng chế độ dự phòng hoặc trả lời hạn chế.

### Google đăng nhập

```dotenv
GOOGLE_CLIENT_ID=your_client_id
GOOGLE_CLIENT_SECRET=your_client_secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/auth/google/callback
```

Callback đăng nhập Google là `/api/auth/google/callback`.
Kết nối Google Calendar/Drive từ giao diện dùng callback riêng `/auth/google/callback` và cấu hình OAuth lưu theo từng tài khoản NexusOffice.

### OCR tiếng Việt

Đặt `vie.traineddata` và `eng.traineddata` vào một thư mục tessdata, sau đó:

```dotenv
OCR_TESSDATA_DIR=D:\ocr\tessdata
```

Không có mô hình tessdata, OCR tiếng Việt có thể không hoạt động hoặc kết quả kém.

### SMTP và quên mật khẩu

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_TLS=true
SMTP_USERNAME=your_username
SMTP_PASSWORD=your_password
SMTP_FROM=no-reply@example.com
APP_URL=http://127.0.0.1:8000
```

Nếu không cấu hình SMTP, môi trường development có thể hiển thị token đặt lại mật khẩu để kiểm thử; production không được dùng chế độ này.

## Kiểm thử

Chạy test với MongoDB cục bộ:

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

Test mặc định dùng `TEST_MONGODB_URI`, hoặc `mongodb://127.0.0.1:27028/` nếu biến này chưa được đặt. Test tạo database ngẫu nhiên có tiền tố `nexusoffice_test_` rồi dọn database sau khi kết thúc.

Nếu MongoDB test chạy ở cổng khác:

```powershell
$env:TEST_MONGODB_URI='mongodb://127.0.0.1:27017/'
.\venv\Scripts\python.exe -m pytest -q
```

## API và giao diện chính

| Đường dẫn | Mục đích |
| --- | --- |
| `/api/auth/*` | Đăng ký, đăng nhập, profile, quên/đặt lại mật khẩu |
| `/api/v1/documents/*` | Văn bản, tải tệp, OCR, lưu trữ |
| `/api/v1/tasks/*` | Công việc và tiến độ |
| `/api/v1/meetings/*` | Biên bản họp và đầu việc |
| `/api/v1/schedules/*` | Lịch cá nhân/phòng ban/toàn công ty |
| `/api/v1/approvals/*` | Phiếu trình ký và phê duyệt |
| `/api/v1/employees/*` | Nhân viên và phòng ban |
| `/api/v1/assistant/*` | Tóm tắt, phân loại, hỏi đáp AI |
| `/api/v1/google/*` | Google Calendar/Drive |
| `/api/v1/settings/*` | Cấu hình tổ chức và phân quyền |
| `/api/health` | Kiểm tra MongoDB |

Các API nghiệp vụ yêu cầu Bearer JWT. Tài khoản `admin` chỉ quản trị tài khoản/phân quyền và không truy cập chức năng nghiệp vụ.

## Bảo mật và dữ liệu

- Mật khẩu được băm trước khi lưu.
- JWT sử dụng `SECRET_KEY`, thuật toán `ALGORITHM` và thời hạn `ACCESS_TOKEN_EXPIRE_MINUTES`.
- Client Secret/token Google được mã hóa bằng khóa suy ra từ `SECRET_KEY`.
- MongoDB lưu dữ liệu nghiệp vụ và lịch sử AI; không dùng SQLite.
- Tệp tài liệu mới lưu trên Google Drive nếu kho đã được cấu hình; tệp cũ có thể còn trong `uploads/`.
- Sao lưu MongoDB cần đi kèm bản sao cấu hình Drive/tệp đang sử dụng để khôi phục đầy đủ.
- Lịch sử AI có thể chứa nội dung tài liệu/câu hỏi người dùng; cần bảo vệ database và log.

## Triển khai

Khi triển khai trên Render hoặc dịch vụ tương tự:

1. Đặt `SECRET_KEY`, `MONGODB_URI`, `MONGODB_DATABASE`, `APP_ENV=production`.
2. Đặt `ADMIN_INITIAL_PASSWORD` riêng tư, dài ít nhất 12 ký tự, không chứa `replace_with`.
3. Đặt Gemini/Google/SMTP nếu chức năng tương ứng cần dùng.
4. Cấu hình start command:

```text
python -m uvicorn main:app --host 0.0.0.0 --port $PORT
```

5. Đảm bảo MongoDB cho phép kết nối từ máy chủ triển khai.
6. Sau deploy, kiểm tra `/api/health` và đăng nhập bằng admin.

Render Environment không đọc `.env` trên máy local. Mọi biến môi trường phải đặt trực tiếp trên dịch vụ triển khai.
