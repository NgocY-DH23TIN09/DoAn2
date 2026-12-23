import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl_rows(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main():
    train = csv_rows(ROOT / "dataset_v5" / "train.csv")
    test = csv_rows(ROOT / "dataset_v5" / "test.csv")
    naming = jsonl_rows(ROOT / "dataset_naming_v2" / "naming.jsonl")
    corpus = jsonl_rows(ROOT / "vi_documents_v2" / "documents.jsonl")

    assert len(train) == 2538, len(train)
    assert len(test) == 635, len(test)
    assert len(naming) == 16000, len(naming)
    assert len(corpus) == 16000, len(corpus)
    assert {row["source"] for row in train + test} == {"synthetic"}
    assert all(row["source"] == "synthetic_vbpl_style" for row in naming)
    assert all(row["source"] == "synthetic_vbpl_style" for row in corpus)
    assert set(row["text"] for row in train).isdisjoint(set(row["text"] for row in test))

    print("dataset_v5 train:", len(train))
    print("dataset_v5 test:", len(test))
    print("dataset_naming_v2:", len(naming))
    print("vi_documents_v2:", len(corpus))
    print("Validation passed; all datasets are synthetic.")


if __name__ == "__main__":
    main()
