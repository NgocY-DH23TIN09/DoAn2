# Phân tích luồng xử lý và thuật toán áp dụng

## 1. Phạm vi

Tài liệu này mô tả cách hệ thống hiện thực các luồng xử lý quan trọng theo mã nguồn. Những chỗ gọi Gemini được phân biệt với logic xác định bằng quy tắc; đây không phải hệ thống mà mọi bước đều do mô hình AI tự xử lý.

## 2. Luồng tiếp nhận và xử lý tài liệu

```text
Người dùng chọn tệp
        │
        ▼
Kiểm tra phần mở rộng, tệp rỗng và giới hạn 10 MB
        │
        ▼
Đọc nội dung theo loại tệp ── PDF/ảnh scan → OCR nếu cần
        │
        ▼
Phân tích Gemini nếu có key ── lỗi/không có key → bộ quy tắc dự phòng
        │
        ▼
Trả đề xuất tên/metadata để người dùng xác nhận (HTTP 202)
        │
        ▼
Chuẩn hóa tên và kiểm tra trùng lặp
        │
        ▼
Tải tệp lên Drive → ghi hồ sơ/metadata vào MongoDB
        │
        ▼
Văn bản chờ người có quyền duyệt
```

### 2.1. Trích xuất văn bản và chọn OCR

`extract_text_from_file()` rẽ nhánh theo phần mở rộng:

- **PDF:** đọc lớp chữ từng trang bằng pypdf. Trang được đưa vào danh sách OCR nếu không có chữ, chỉ nhận diện giống số trang, có ảnh scan lớn với lớp chữ ít, hoặc lỗi khi đọc.
- **OCR PDF:** dựng ảnh trang bằng PDFium ở độ phân giải thích ứng, giới hạn kích thước ảnh tối đa 12 triệu pixel; chỉ xử lý tối đa 20 trang ảnh trong một lượt.
- **Chọn kết quả mỗi trang:** dùng kết quả OCR nếu số ký tự OCR dài hơn lớp chữ đã trích xuất. Các trang khác vẫn giữ nội dung native; kết quả có thể là kết hợp hai phương thức.
- **DOCX:** đọc đoạn và bảng theo thứ tự tài liệu.
- **TXT/MD/CSV:** đọc UTF-8, bỏ qua byte không hợp lệ.
- **JPG/JPEG/PNG:** chỉnh hướng theo EXIF, chuyển grayscale, tăng tương phản/kích thước rồi OCR.
- **PDF có mật khẩu, thiếu thư viện hoặc OCR không khả dụng:** trả cảnh báo thay vì giả định đã đọc được nội dung.

OCR dùng Tesseract với ngôn ngữ `vie+eng`, thông qua tesserocr hoặc pytesseract nếu máy có Tesseract CLI. Chất lượng OCR phụ thuộc cấu hình và dữ liệu ngôn ngữ cài trên máy chủ.

### 2.2. Phân loại và nhận diện tên văn bản

`analyze_document()` dùng chiến lược ưu tiên mô hình rồi fallback:

1. Chuẩn hóa tiêu đề/nội dung để hỗ trợ tìm từ khóa không phân biệt dấu.
2. Nếu có `GEMINI_API_KEY`, gửi prompt và schema JSON cho Gemini. Với PDF/ảnh, có thể gửi cả văn bản trích xuất và nội dung tệp gốc; phần văn bản đưa vào prompt bị giới hạn 40.000 ký tự.
3. Kết quả Gemini gồm loại, nhóm, tiêu đề, tóm tắt, lý do, số thứ tự, số hiệu, mã loại, đơn vị ban hành, tên tài liệu, confidence và trường chưa chắc chắn.
4. Nếu thiếu key, Gemini lỗi hoặc kết quả không hợp lệ, dùng quy tắc:
   - Tìm từ khóa loại văn bản ở phần đầu văn bản/tên tệp.
   - Xác định nhóm theo nhóm hiện có, tiêu đề chủ đề, từ khóa gợi ý (nhân sự, tài chính, mua sắm, đào tạo, kỳ thi), trường “về việc”, hoặc nhóm mặc định theo loại.
   - Trích số hiệu bằng biểu thức chính quy; tách số thứ tự, mã loại, đơn vị và tiêu đề khi có mẫu phù hợp.
5. Chuẩn hóa tên nhóm và giữ lại tên nhóm hiện có nếu khóa chuẩn hóa tương đương.
6. Tên chuẩn chỉ tự ghép khi đủ bốn thành phần, số thứ tự hợp lệ, confidence ít nhất `0.75` và không còn trường chưa chắc chắn. Trường hợp khác tạo tên dự phòng theo loại, tiêu đề và ngày tải lên.

Đây là hỗn hợp **sinh có cấu trúc bằng Gemini** và **heuristic/regex**; fallback không có khả năng hiểu ngữ nghĩa như mô hình.

### 2.3. Xác nhận, chống trùng và lưu tệp

- Luồng upload thư viện luôn yêu cầu xác nhận metadata. Lần phân tích đầu trả `202` cùng đề xuất để giao diện hiển thị; kể cả khi AI confidence cao cũng chưa tự lưu tệp.
- Sau xác nhận, số thứ tự được chuẩn hóa về chữ số và ít nhất hai ký tự; mã loại được ánh xạ về dạng chuẩn như QĐ, CV, BB, TB, KH, BC; các thành phần tên được làm sạch ký tự không hợp lệ.
- Tên chuẩn chỉ được dùng khi các thành phần cần thiết hợp lệ; nếu thiếu trường, giữ tên gốc.
- Trước khi lưu, kiểm tra tên trên Drive và các trường số hiệu/tên trong MongoDB. Index unique trong MongoDB là lớp bảo vệ bổ sung cho một số trường.
- Tệp được tải lên Drive trước khi ghi hồ sơ MongoDB. Nếu insert thất bại có thể hủy tệp vừa tải; trong lỗi database không xác định, hệ thống kiểm tra lại hồ sơ trước khi báo lỗi để tránh tạo bản ghi/tệp trùng khi người dùng thử lại.
- Văn bản được tạo với trạng thái `pending`; Manager/Admin duyệt thành `approved` hoặc `rejected`.

## 3. Thuật toán tìm nguồn và hỏi đáp tài liệu

`POST /api/v1/assistant/ask` thực hiện truy xuất theo từ khóa trước khi gọi mô hình:

1. Chuẩn hóa câu hỏi bằng casefold, bỏ dấu Unicode và thay `đ` thành `d`; tách token chữ/số.
2. Loại một danh sách từ dừng tiếng Việt đơn giản; nếu loại hết thì dùng lại từ khóa ban đầu.
3. Nếu người dùng chỉ định tài liệu, xác thực các ObjectId và giới hạn tối đa 100 ID.
4. Lấy tài liệu theo thời gian mới nhất, tối đa 500 hồ sơ. Có thêm một bản ghi để xác định chính xác việc chạm giới hạn và trả cảnh báo phạm vi.
5. Với mỗi tài liệu, chọn `content`; nếu trống thì dùng `ai_summary`. Chia văn bản thành cửa sổ 700 ký tự, bước trượt 400 ký tự.
6. Một đoạn cần khớp ít nhất `ceil(số từ khóa / 2)` từ. Điểm đoạn là `5 × số từ khóa khớp`, cộng 8 nếu câu hỏi về người ký và đoạn có dòng liên quan chữ ký. Điểm tài liệu cộng số từ khóa xuất hiện trong tiêu đề.
7. Lấy đoạn tốt nhất cho mỗi tài liệu, sắp điểm giảm dần và chọn tối đa 5 nguồn.
8. Nếu không có nguồn đủ điểm, trả thông báo không tìm thấy căn cứ. Nếu có nguồn, Gemini trả lời chỉ dựa trên các đoạn và gắn số nguồn; khi Gemini không sẵn sàng, hệ thống trả các đoạn để người dùng tự đối chiếu.

Đây là tìm kiếm heuristic theo token và cửa sổ ký tự, **không phải** tìm kiếm vector/embedding hay full-text index ngữ nghĩa. Chất lượng phụ thuộc từ khóa trong câu hỏi và nội dung trích xuất.

## 4. Tóm tắt và lịch sử AI

- Tóm tắt thông thường gọi Gemini với hướng dẫn bảo toàn ý chính, trách nhiệm, số liệu, điều kiện và thời hạn.
- Nếu thiếu API key, Gemini lỗi hoặc không trả nội dung, summarizer trả chuỗi dự phòng dựa trên nguyên văn đầu vào; nội dung rất ngắn/trống có thông báo riêng.
- Với một số tài liệu có OCR nhưng không có Gemini, hệ thống trích phần “về việc” và các điều khoản; nếu không nhận ra cấu trúc đó, phần thân văn bản được giữ làm fallback. Đây là trích chọn theo mẫu, không phải tóm tắt ngữ nghĩa.
- Tương tác AI được ghi vào `ai_interactions`. Lỗi ghi lịch sử không làm mất kết quả AI; response có cảnh báo.

## 5. Trích xuất đầu việc từ biên bản họp

Sau khi tạo biên bản:

1. Ghi chú được gửi qua summarizer để tạo tóm tắt.
2. Chương trình chia ghi chú theo dòng, bỏ ký tự bullet đầu dòng.
3. Dòng nào chứa một trong các từ/cụm `cần`, `phải`, `giao`, `hoàn thành`, `trước ngày`, `phụ trách`, `triển khai`, `kiểm tra` được nhận là đầu việc.
4. Nếu không dòng nào khớp, tạo một đầu việc mặc định yêu cầu rà soát nội dung cuộc họp.
5. Người dùng có thể chọn đầu việc và tạo bản ghi task mới, gán người thực hiện và deadline.

Tách đầu việc hiện là **lọc từ khóa theo dòng**, chưa tự nhận dạng người chịu trách nhiệm, ngày hạn hoặc cấu trúc nhiệm vụ bằng NLP.

## 6. Thuật toán trình ký và xử lý đồng thời

- Khi tạo phiếu, hệ thống chuẩn hóa danh sách người duyệt, loại ID trùng, kiểm tra tài khoản tồn tại/đang hoạt động và số lượng theo cấu hình.
- Mã phiếu tạo từ ngày và ObjectId; index unique hỗ trợ tránh trùng mã.
- Phiếu bắt đầu `pending`, stage 1; lịch sử có sự kiện khởi tạo.
- Khi duyệt:
  - Kiểm tra phiếu còn `pending`.
  - Xác định người duyệt đúng stage. Handler có nhánh cho Admin, nhưng middleware ở `main.py` hiện chặn Admin trên đường dẫn `/api/v1/approvals`; vì vậy ngoại lệ trong handler không sử dụng được qua route hiện tại.
  - Từ chối kết thúc phiếu; chấp thuận cấp cuối chuyển sang `approved`; chấp thuận cấp một trong luồng hai cấp tăng stage, phiếu vẫn `pending`.
  - Ghi quyết định bằng MongoDB update có điều kiện đồng thời theo `_id`, `status=pending` và `approval_stage` hiện tại.
- Nếu một request đồng thời đã đổi trạng thái/stage, request còn lại không update được và nhận lỗi xung đột `409`. Cách cập nhật so sánh-trước-khi-ghi này hạn chế duyệt hai lần hoặc vượt cấp.

## 7. Quyền truy cập và lọc dữ liệu

- JWT xác định người dùng; dependency backend kiểm tra tài khoản, vai trò, module và action.
- Middleware ánh xạ một số URL/method sang module/action để chặn thêm ở lớp HTTP. Router vẫn có dependency quyền riêng cho nhiều endpoint.
- Với công việc, Employee bị giới hạn truy vấn theo `assignee_id` và không được thao tác công việc người khác.
- Với lịch, truy vấn mặc định là hợp của lịch công ty, lịch phòng ban trùng phòng và lịch do chính người dùng sở hữu; bộ lọc scope không bỏ qua điều kiện visibility.
- Quyền phân hệ của Employee lấy từ override tài khoản hoặc cấu hình hệ thống. Manager có quyền nghiệp vụ đầy đủ; Admin bị giới hạn khỏi nghiệp vụ thông thường và dùng các API quản trị cho phép.

## 8. Thời gian lịch

- Validator nhận datetime có múi giờ và chuyển sang UTC.
- Nếu datetime không có timezone, gán múi giờ Việt Nam UTC+7 trước khi chuyển UTC.
- Khi tạo/sửa, kiểm tra `end_time > start_time`; danh sách được lọc theo quyền rồi sắp xếp tăng dần theo giờ bắt đầu.
- API trả thời gian ISO 8601 UTC. Quy tắc này tránh lưu thời gian không thống nhất giữa các máy, nhưng phía giao diện cần hiển thị theo timezone mong muốn.

## 9. Kiểm thử đã có cho các luồng

Các bài test hiện có bao phủ những hành vi quan trọng:

- `test_extractor.py`: OCR bổ sung trang scan, giữ nội dung native và thứ tự paragraph/table DOCX.
- `test_document_storage.py`: chuẩn hóa tên, bắt buộc xác nhận upload, chống trùng, rollback trường hợp lỗi lưu và đọc lại tài liệu.
- `test_workflow_regressions.py`: phân quyền, trình ký đồng thời/hai cấp, hỏi đáp chữ ký/giới hạn phạm vi, lịch, task và audit.
- `test_summarizer.py`: cấu hình Gemini và cách xử lý key mẫu.

Các test này kiểm tra hành vi được triển khai, không chứng minh độ chính xác tổng quát của OCR, phân loại AI hoặc chất lượng tóm tắt trên mọi tài liệu.

## 10. Nhận xét

Các luồng có tính quyết định và có kiểm soát rõ gồm xác thực quyền, lọc visibility, chuẩn hóa tên, giới hạn phạm vi tìm kiếm, xử lý múi giờ và chuyển trạng thái trình ký. AI hỗ trợ các tác vụ ngôn ngữ nhưng kết quả phân tích tài liệu được người dùng xác nhận trước khi lưu. Những phần còn dựa trên từ khóa/regex (OCR chọn trang, fallback phân loại, tìm nguồn hỏi đáp, tách action item) có thể bỏ sót nội dung diễn đạt khác mẫu; cần giữ cảnh báo và bước kiểm tra của người dùng thay vì coi kết quả tự động là tuyệt đối.
