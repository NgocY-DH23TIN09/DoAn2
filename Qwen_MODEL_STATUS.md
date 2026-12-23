# Trạng thái mô hình và dữ liệu AI

## NexusOffice production

- Mã nguồn đang dùng Gemini cho phân tích/tóm tắt tài liệu.
- Mô hình cấu hình trong `.env`: `gemini-2.5-flash`.
- Không tìm thấy/không xác nhận mô hình Qwen đang hoạt động trong workspace này.
- Không xác nhận có lượt huấn luyện Qwen đang chạy.

## Bộ dữ liệu

- `D:\Phân loại Qwen v5\dataset_v5`: 2538 train, 635 test riêng.
- `D:\Phân loại Qwen v5\dataset_naming_v2`: 16000 văn bản VBPL-style synthetic.
- `D:\Phân loại Qwen v5\vi_documents_v2`: 20000 văn bản kho tham chiếu synthetic rộng hơn. Không được giả định toàn bộ dữ liệu trong kho đã được dùng trong một phép thử.

## Nhãn nguồn đã chuẩn hóa

- `VBPL_Legacy`
- `ViLegalText`
- `Mau_sai_v4`
- `Mo_phong`

Các bộ dữ liệu trên là synthetic recreation và không phải bản sao đã xác minh nguồn VBPL/ViLegalText.
