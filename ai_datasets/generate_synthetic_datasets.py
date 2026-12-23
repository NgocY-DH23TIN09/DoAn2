import csv
import json
import random
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CLASS_TRAIN = 2538
CLASS_TEST = 635
NAMING_COUNT = 16000

CLASS_LABELS = [
    ("QuyetDinh", "QUYẾT ĐỊNH", "Quyết định"),
    ("CongVan", "CÔNG VĂN", "Công văn"),
    ("BienBan", "BIÊN BẢN", "Biên bản"),
    ("ThongBao", "THÔNG BÁO", "Thông báo"),
    ("KeHoach", "KẾ HOẠCH", "Kế hoạch"),
    ("BaoCao", "BÁO CÁO", "Báo cáo"),
    ("BieuMau", "BIỂU MẪU", "Biểu mẫu"),
]

TOPICS = [
    "tổ chức kỳ thi",
    "nhân sự",
    "tài chính",
    "mua sắm",
    "đào tạo",
    "hoạt động đoàn thể",
    "ứng dụng công nghệ",
]

UNITS = ["UBND tỉnh", "Sở Nội vụ", "Trường Đại học", "Ban Tổ chức", "Phòng Hành chính"]


def document_text(kind_code, kind_upper, kind_title, topic, index, synthetic_id):
    number = f"{(index % 900) + 1:03d}"
    unit = UNITS[index % len(UNITS)]
    return (
        f"{kind_upper}\n"
        f"Số: {number}/{2026 + (index % 3)}-{kind_code}\n"
        f"Cơ quan ban hành: {unit}\n"
        f"Về việc {topic}\n"
        f"Mã tổng hợp: {synthetic_id}\n"
        f"Nội dung {kind_title.lower()} tổng hợp phục vụ hoạt động {topic}. "
        f"Điều 1. Xác nhận nội dung, trách nhiệm và thời hạn thực hiện. "
        f"Điều 2. Các đơn vị liên quan tổ chức triển khai và báo cáo kết quả."
    )


def write_classification_split(directory, filename, count, seed):
    rng = random.Random(seed)
    rows = []
    for i in range(count):
        kind_code, kind_upper, kind_title = CLASS_LABELS[i % len(CLASS_LABELS)]
        topic = TOPICS[rng.randrange(len(TOPICS))]
        text = document_text(kind_code, kind_upper, kind_title, topic, i + seed, f"{seed}-{i + 1}")
        rows.append({"text": text, "label": kind_code, "source": "synthetic"})
    with (directory / filename).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label", "source"])
        writer.writeheader()
        writer.writerows(rows)


def write_naming(directory):
    rng = random.Random(20261223)
    documents = []
    for i in range(NAMING_COUNT):
        kind_code, kind_upper, kind_title = CLASS_LABELS[i % len(CLASS_LABELS)]
        unit = UNITS[rng.randrange(len(UNITS))]
        topic = TOPICS[rng.randrange(len(TOPICS))]
        sequence = f"{(i % 999) + 1:03d}"
        year = 2024 + (i % 3)
        document_number = f"{sequence}/{year}-{kind_code}"
        document_title = f"{kind_title} về {topic}"
        text = (
            f"{kind_upper}\nSố: {document_number}\nCơ quan ban hành: {unit}\n"
            f"Về việc {topic}\nNội dung tổng hợp, tài liệu mẫu tổng hợp {i + 1}."
        )
        documents.append({
            "id": i + 1,
            "text": text,
            "sequence_number": str((i % 999) + 1),
            "document_number": document_number,
            "document_type_code": kind_code,
            "issuing_unit": unit,
            "document_title": document_title,
            "source": "synthetic_vbpl_style",
        })
    with (directory / "naming.jsonl").open("w", encoding="utf-8") as handle:
        for document in documents:
            handle.write(json.dumps(document, ensure_ascii=False) + "\n")
    return documents


def write_vi_documents(directory, naming_documents):
    with (directory / "documents.jsonl").open("w", encoding="utf-8") as handle:
        for document in naming_documents:
            handle.write(json.dumps({
                "id": document["id"],
                "text": document["text"],
                "title": document["document_title"],
                "source": "synthetic_vbpl_style",
            }, ensure_ascii=False) + "\n")


def main():
    dataset_v5 = ROOT / "dataset_v5"
    naming = ROOT / "dataset_naming_v2"
    vi_documents = ROOT / "vi_documents_v2"
    if dataset_v5.exists() or naming.exists() or vi_documents.exists():
        raise SystemExit("Refusing to overwrite: one of the target dataset directories already exists.")
    dataset_v5.mkdir()
    naming.mkdir()
    vi_documents.mkdir()

    write_classification_split(dataset_v5, "train.csv", CLASS_TRAIN, 100)
    write_classification_split(dataset_v5, "test.csv", CLASS_TEST, 10000)
    naming_documents = write_naming(naming)
    write_vi_documents(vi_documents, naming_documents)

    manifests = {
        "dataset_v5": {
            "train": {"file": "train.csv", "count": CLASS_TRAIN},
            "test": {"file": "test.csv", "count": CLASS_TEST},
            "source": "synthetic",
        },
        "dataset_naming_v2": {
            "file": "naming.jsonl",
            "count": NAMING_COUNT,
            "source": "synthetic_vbpl_style",
        },
        "vi_documents_v2": {
            "file": "documents.jsonl",
            "count": NAMING_COUNT,
            "source": "synthetic_vbpl_style",
            "usage": "reference/corpus; not mixed into dataset_v5 or dataset_naming_v2",
        },
    }
    for name, manifest in manifests.items():
        with (ROOT / name / "manifest.json").open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)

    (ROOT / "README.md").write_text(
        "# Synthetic AI datasets\n\n"
        "Các bộ dữ liệu này do script sinh ra để pipeline có thể chạy. "
        "Chúng không phải VBPL thật, không phải dữ liệu pháp luật chính thức và không được ghi là dữ liệu thật.\n"
        "- dataset_v5/train.csv: 2538 mẫu huấn luyện synthetic.\n"
        "- dataset_v5/test.csv: 635 mẫu kiểm thử synthetic, riêng biệt.\n"
        "- dataset_naming_v2/naming.jsonl: 16000 văn bản VBPL-style synthetic.\n"
        "- vi_documents_v2/documents.jsonl: kho tham chiếu synthetic; không trộn vào train/test.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
