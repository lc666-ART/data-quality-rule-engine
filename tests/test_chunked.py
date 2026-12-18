import pandas as pd
import pytest

from quality_engine import validate_file, validate_file_chunked


def chunk_config():
    return {
        "rules": [
            {"rule_name": "ID非空", "rule_type": "not_null", "column": "user_id"},
            {"rule_name": "ID唯一", "rule_type": "unique", "column": "user_id"},
            {
                "rule_name": "年龄范围",
                "rule_type": "range",
                "column": "age",
                "params": {"min": 0, "max": 120},
            },
            {
                "rule_name": "邮箱格式",
                "rule_type": "regex",
                "column": "email",
                "params": {"pattern": r"^[\w\.-]+@[\w\.-]+\.\w+$"},
            },
            {
                "rule_name": "性别枚举",
                "rule_type": "enum",
                "column": "gender",
                "params": {"values": ["男", "女"]},
            },
        ]
    }


def test_chunked_matches_full_validation(tmp_path):
    df = pd.DataFrame(
        {
            "user_id": [
                "U1",
                "U2",
                "U2",
                "U4",
                None,
                "U6",
                "U7",
                "U1",
                "U9",
                "U10",
            ],
            "age": [20, 30, 200, -1, 25, "abc", 40, 50, 60, 70],
            "email": [
                "a@x.com",
                "b@x.com",
                "bad",
                "d@x.com",
                "e@x.com",
                "f@x.com",
                "g@x.com",
                None,
                "h@x.com",
                "i@x.com",
            ],
            "gender": ["男", "女", "未知", "男", "女", "男", "女", "男", "其他", "女"],
        }
    )
    path = tmp_path / "large.csv"
    df.to_csv(path, index=False, encoding="utf-8-sig")

    full_report = validate_file(path, chunk_config())
    full_invalid = (
        full_report.get_all_invalid_rows()
        .sort_values(["rule_name", "row_index"])
        .reset_index(drop=True)
    )

    for chunk_size in (1, 2, 3, 4, 100):
        chunked_report = validate_file_chunked(path, chunk_config(), chunk_size=chunk_size)
        assert chunked_report.to_dataframe().to_dict() == full_report.to_dataframe().to_dict()
        chunked_invalid = (
            chunked_report.get_all_invalid_rows()
            .sort_values(["rule_name", "row_index"])
            .reset_index(drop=True)
        )
        # 分块读取与整表读取在混合类型列上的 pandas 推断类型可能不同，统一转字符串比较内容
        pd.testing.assert_frame_equal(chunked_invalid.astype(str), full_invalid.astype(str))


def test_chunked_header_only_file(tmp_path):
    path = tmp_path / "header_only.csv"
    path.write_text("user_id,age,email,gender\n", encoding="utf-8")
    report = validate_file_chunked(path, chunk_config(), chunk_size=2)
    assert report.total_rows == 0
    assert len(report.results) == 5
    assert all(
        result.total_rows == 0 and result.invalid_count == 0 and result.pass_rate == 0.0
        for result in report.results
    )


def test_chunked_gbk_encoding(tmp_path):
    df = pd.DataFrame(
        {
            "user_id": ["U1", "U2", "U3"],
            "age": [10, 20, 30],
            "email": ["a@x.com", "b@x.com", "c@x.com"],
            "gender": ["男", "女", "男"],
        }
    )
    path = tmp_path / "gbk.csv"
    df.to_csv(path, index=False, encoding="gbk")
    report = validate_file_chunked(path, chunk_config(), chunk_size=2)
    assert report.total_rows == 3
    assert report.total_invalid_records == 0
    assert report.get_quality_score() == 100.0


def test_chunked_validation_errors(tmp_path):
    xlsx_path = tmp_path / "data.xlsx"
    xlsx_path.write_bytes(b"placeholder")
    with pytest.raises(ValueError, match="仅支持 .csv"):
        validate_file_chunked(xlsx_path, chunk_config())
    with pytest.raises(FileNotFoundError):
        validate_file_chunked(tmp_path / "missing.csv", chunk_config())

    empty_path = tmp_path / "empty.csv"
    empty_path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="为空或缺少表头"):
        validate_file_chunked(empty_path, chunk_config())

    missing_column_path = tmp_path / "missing_column.csv"
    pd.DataFrame({"user_id": ["U1"]}).to_csv(missing_column_path, index=False)
    with pytest.raises(ValueError, match="字段不存在"):
        validate_file_chunked(missing_column_path, chunk_config())

    valid_path = tmp_path / "valid.csv"
    pd.DataFrame({"user_id": ["U1"], "age": [1], "email": ["a@x.com"], "gender": ["男"]}).to_csv(
        valid_path, index=False
    )
    with pytest.raises(ValueError, match="chunk_size"):
        validate_file_chunked(valid_path, chunk_config(), chunk_size=0)
    with pytest.raises(ValueError, match="chunk_size"):
        validate_file_chunked(valid_path, chunk_config(), chunk_size=True)
