import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine

from quality_engine import (
    batch_results_to_dataframe,
    load_batch_tasks,
    read_data_file,
    read_database_table,
    run_batch,
    run_engine_by_config,
    validate_file,
    validate_table,
)


@pytest.fixture
def rules_config():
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
        ]
    }


@pytest.fixture
def user_df():
    return pd.DataFrame(
        {
            "user_id": ["U1", "U2", "U2", None],
            "age": [20, 200, 30, 40],
            "email": ["a@x.com", "b@x.com", "bad", "d@x.com"],
        }
    )


def test_export_summary_and_invalid_csv(user_df, rules_config, tmp_path):
    report = run_engine_by_config(user_df, rules_config)
    summary_path = report.export_summary(tmp_path / "out" / "summary.csv")
    detail_path = report.export_invalid_rows(tmp_path / "out" / "detail.csv")
    assert summary_path.is_file()
    assert detail_path.is_file()

    summary_back = pd.read_csv(summary_path, encoding="utf-8-sig")
    assert summary_back["rule_name"].tolist() == ["ID非空", "ID唯一", "年龄范围"]
    detail_back = pd.read_csv(detail_path, encoding="utf-8-sig")
    assert len(detail_back) == 4
    assert {"rule_name", "rule_type", "row_index"}.issubset(detail_back.columns)


def test_export_excel_sheets_and_single_tables(user_df, rules_config, tmp_path):
    report = run_engine_by_config(user_df, rules_config)

    workbook = report.export_excel(tmp_path / "reports" / "report.xlsx")
    assert workbook.is_file()
    sheets = pd.read_excel(workbook, sheet_name=None)
    assert set(sheets.keys()) == {"规则汇总", "异常明细"}
    assert len(sheets["规则汇总"]) == 3
    assert len(sheets["异常明细"]) == 4

    summary_xlsx = report.export_summary(tmp_path / "summary.xlsx")
    detail_xlsx = report.export_invalid_rows(tmp_path / "detail.xlsx")
    assert len(pd.read_excel(summary_xlsx)) == 3
    assert len(pd.read_excel(detail_xlsx)) == 4


def test_export_unsupported_suffix(user_df, rules_config, tmp_path):
    report = run_engine_by_config(user_df, rules_config)
    with pytest.raises(ValueError, match="不支持的导出格式"):
        report.export_summary(tmp_path / "summary.txt")
    with pytest.raises(ValueError, match="仅支持 .xlsx"):
        report.export_excel(tmp_path / "report.xls")


def test_validate_file_csv_utf8_and_gbk(user_df, rules_config, tmp_path):
    utf8_path = tmp_path / "users_utf8.csv"
    user_df.to_csv(utf8_path, index=False, encoding="utf-8")
    report = validate_file(utf8_path, rules_config)
    assert report.total_rows == 4
    assert [r.invalid_count for r in report.results] == [1, 2, 1]

    gbk_path = tmp_path / "users_gbk.csv"
    user_df.to_csv(gbk_path, index=False, encoding="gbk")
    report_gbk = validate_file(gbk_path, rules_config)
    assert report_gbk.total_rows == 4
    assert [r.invalid_count for r in report_gbk.results] == [1, 2, 1]


def test_validate_file_excel(user_df, rules_config, tmp_path):
    path = tmp_path / "users.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        user_df.to_excel(writer, index=False, sheet_name="users")
        pd.DataFrame({"other": [1]}).to_excel(writer, index=False, sheet_name="other")

    report_default = validate_file(path, rules_config)
    assert report_default.total_rows == 4
    report_named = validate_file(path, rules_config, sheet_name="users")
    assert report_named.total_rows == 4


def test_read_data_file_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_data_file(tmp_path / "missing.csv")
    txt_path = tmp_path / "data.txt"
    txt_path.write_text("a,b", encoding="utf-8")
    with pytest.raises(ValueError, match="不支持的文件格式"):
        read_data_file(txt_path)


def test_database_validation(user_df, rules_config, tmp_path):
    db_path = tmp_path / "demo.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    db_engine = create_engine(db_url)
    user_df.to_sql("users", db_engine, index=False)
    db_engine.dispose()

    df_back = read_database_table(db_url, "users")
    assert len(df_back) == 4

    report = validate_table(db_url, "users", rules_config)
    assert report.total_rows == 4
    assert [r.invalid_count for r in report.results] == [1, 2, 1]
    assert report.get_quality_score() == 66.67
    assert report.get_quality_level() == "较差"

    with pytest.raises(ValueError, match="数据表不存在"):
        read_database_table(db_url, "missing_table")
    with pytest.raises(ValueError, match="数据表不存在"):
        validate_table(db_url, "missing_table", rules_config)


def test_run_batch_files_and_database(user_df, rules_config, tmp_path):
    csv_path = tmp_path / "users.csv"
    user_df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    xlsx_path = tmp_path / "users.xlsx"
    user_df.to_excel(xlsx_path, index=False, engine="openpyxl")

    db_path = tmp_path / "demo.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    db_engine = create_engine(db_url)
    user_df.to_sql("users", db_engine, index=False)
    db_engine.dispose()

    tasks = [
        {"name": "CSV任务", "path": str(csv_path)},
        {"name": "Excel任务", "path": str(xlsx_path)},
        {"name": "数据库任务", "db_url": db_url, "table_name": "users"},
    ]
    export_dir = tmp_path / "reports"
    results = run_batch(tasks, rules_config, export_dir=export_dir)
    assert len(results) == 3
    for result in results:
        assert result.rule_count == 3
        assert result.total_rows == 4
        assert result.invalid_row_count == 3
        assert result.total_invalid_records == 4
        assert result.quality_score == 66.67
        assert result.quality_level == "较差"
        assert result.summary_path and Path(result.summary_path).is_file()
        assert result.detail_path and Path(result.detail_path).is_file()

    assert [r.task_name for r in results] == ["CSV任务", "Excel任务", "数据库任务"]
    summary_df = batch_results_to_dataframe(results)
    assert summary_df["task_name"].tolist() == ["CSV任务", "Excel任务", "数据库任务"]
    assert "quality_score" in summary_df.columns
    assert len(summary_df) == 3


def test_run_batch_relative_path_from_tasks_file(user_df, rules_config, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    user_df.to_csv(data_dir / "users.csv", index=False, encoding="utf-8-sig")
    config_dir = tmp_path / "configs"
    config_dir.mkdir()
    tasks_file = config_dir / "tasks.json"
    tasks_file.write_text(
        json.dumps(
            {"tasks": [{"name": "相对路径任务", "path": "../data/users.csv"}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    results = run_batch(tasks_file, rules_config)
    assert len(results) == 1
    assert results[0].task_name == "相对路径任务"
    assert results[0].total_rows == 4
    assert results[0].summary_path is None
    assert results[0].detail_path is None


def test_run_batch_invalid_tasks(rules_config):
    with pytest.raises(ValueError, match="缺少数据源"):
        run_batch([{"name": "empty"}], rules_config)
    with pytest.raises(ValueError, match="必须是对象"):
        run_batch(["not-a-dict"], rules_config)


def test_load_batch_tasks_variants_and_errors(tmp_path):
    assert load_batch_tasks([{"name": "a"}]) == [{"name": "a"}]
    assert load_batch_tasks({"tasks": [{"name": "b"}]}) == [{"name": "b"}]

    with pytest.raises(FileNotFoundError):
        load_batch_tasks(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError, match="不是合法 JSON"):
        load_batch_tasks(bad)
    with pytest.raises(ValueError, match="缺少 tasks"):
        load_batch_tasks({"foo": []})
    with pytest.raises(ValueError, match="任务列表"):
        load_batch_tasks({"tasks": "x"})
    with pytest.raises(ValueError, match="必须是列表"):
        load_batch_tasks(123)
