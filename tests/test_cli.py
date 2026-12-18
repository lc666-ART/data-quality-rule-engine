import json
import os
import subprocess
import sys
from pathlib import Path

from quality_engine.main import main

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args, cwd=PROJECT_ROOT):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "quality_engine", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )


def write_config(path: Path) -> Path:
    config = {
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
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


def test_cli_demo_and_excel_export(tmp_path):
    excel_path = tmp_path / "reports" / "demo.xlsx"
    result = run_cli("demo", "--excel", str(excel_path))
    assert result.returncode == 0, result.stderr
    assert "总数据量: 5" in result.stdout
    assert "质量评分: 70.00" in result.stdout
    assert "用户ID非空校验" in result.stdout
    assert excel_path.is_file()


def test_cli_validate_exports_history_and_compare(tmp_path):
    config_path = write_config(tmp_path / "rules.json")
    dirty_csv = tmp_path / "dirty.csv"
    dirty_csv.write_text("user_id,age\nU1,20\nU2,200\nU2,-1\n,30\n", encoding="utf-8")
    clean_csv = tmp_path / "clean.csv"
    clean_csv.write_text("user_id,age\nU1,20\nU2,30\nU3,40\nU4,50\n", encoding="utf-8")
    history_db = tmp_path / "history.db"
    export_dir = tmp_path / "out"
    excel_path = tmp_path / "out" / "report.xlsx"

    result = run_cli(
        "validate",
        "--input",
        str(dirty_csv),
        "--config",
        str(config_path),
        "--output-dir",
        str(export_dir),
        "--excel",
        str(excel_path),
        "--history-db",
        str(history_db),
        "--dataset-name",
        "脏数据批次",
    )
    assert result.returncode == 0, result.stderr
    assert "质量评分: 58.33" in result.stdout
    assert "历史记录已保存: id=1" in result.stdout
    assert (export_dir / "dirty_规则汇总.csv").is_file()
    assert (export_dir / "dirty_异常明细.csv").is_file()
    assert excel_path.is_file()

    result2 = run_cli(
        "validate",
        "--input",
        str(clean_csv),
        "--config",
        str(config_path),
        "--history-db",
        str(history_db),
        "--dataset-name",
        "清洗后批次",
        "--chunk-size",
        "2",
    )
    assert result2.returncode == 0, result2.stderr
    assert "质量评分: 100.00" in result2.stdout
    assert "历史记录已保存: id=2" in result2.stdout

    list_result = run_cli("history", "list", "--db", str(history_db))
    assert list_result.returncode == 0, list_result.stderr
    assert "脏数据批次" in list_result.stdout
    assert "清洗后批次" in list_result.stdout

    compare_result = run_cli(
        "history",
        "compare",
        "--db",
        str(history_db),
        "--baseline",
        "1",
        "--current",
        "2",
    )
    assert compare_result.returncode == 0, compare_result.stderr
    assert "评分变化: +41.67" in compare_result.stdout
    assert "improved" in compare_result.stdout
    assert "规则级对比" in compare_result.stdout


def test_cli_batch_with_history(tmp_path):
    config_path = write_config(tmp_path / "rules.json")
    csv_path = tmp_path / "users.csv"
    csv_path.write_text("user_id,age\nU1,20\nU2,30\n", encoding="utf-8")
    tasks_path = tmp_path / "tasks.json"
    tasks_path.write_text(
        json.dumps(
            {"tasks": [{"name": "测试任务", "path": str(csv_path)}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    export_dir = tmp_path / "batch_out"
    history_db = tmp_path / "history.db"

    result = run_cli(
        "batch",
        "--tasks",
        str(tasks_path),
        "--config",
        str(config_path),
        "--export-dir",
        str(export_dir),
        "--history-db",
        str(history_db),
    )
    assert result.returncode == 0, result.stderr
    assert "批量校验结果汇总" in result.stdout
    assert "测试任务" in result.stdout
    assert "历史记录已保存: 1 条" in result.stdout
    assert (export_dir / "测试任务_规则汇总.csv").is_file()
    assert (export_dir / "测试任务_异常明细.csv").is_file()

    list_result = run_cli("history", "list", "--db", str(history_db))
    assert list_result.returncode == 0, list_result.stderr
    assert "测试任务" in list_result.stdout


def test_cli_error_exit_codes(tmp_path):
    result = run_cli("validate", "--input", str(tmp_path / "missing.csv"))
    assert result.returncode == 1
    assert "校验失败" in result.stderr

    result = run_cli("batch", "--tasks", str(tmp_path / "missing.json"))
    assert result.returncode == 1
    assert "批量校验失败" in result.stderr

    history_db = tmp_path / "empty_history.db"
    result = run_cli("history", "list", "--db", str(history_db))
    assert result.returncode == 0
    assert "暂无历史记录" in result.stdout

    result = run_cli(
        "history",
        "compare",
        "--db",
        str(history_db),
        "--baseline",
        "1",
        "--current",
        "2",
    )
    assert result.returncode == 1
    assert "历史对比失败" in result.stderr


def test_main_in_process_commands(tmp_path, capsys):
    assert main(["demo"]) == 0
    assert "总数据量: 5" in capsys.readouterr().out

    assert main(["validate", "--input", str(tmp_path / "missing.csv")]) == 1
    captured = capsys.readouterr()
    assert "校验失败" in captured.err

    history_db = tmp_path / "history.db"
    assert main(["history", "list", "--db", str(history_db)]) == 0
    assert "暂无历史记录" in capsys.readouterr().out

    config_path = write_config(tmp_path / "rules.json")
    csv_path = tmp_path / "users.csv"
    csv_path.write_text("user_id,age\nU1,20\nU2,30\n", encoding="utf-8")
    assert (
        main(
            [
                "validate",
                "--input",
                str(csv_path),
                "--config",
                str(config_path),
                "--history-db",
                str(history_db),
                "--dataset-name",
                "内存测试批次",
                "--excel",
                str(tmp_path / "demo_report.xlsx"),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["history", "list", "--db", str(history_db)]) == 0
    assert "内存测试批次" in capsys.readouterr().out

    tasks_path = tmp_path / "tasks.json"
    tasks_path.write_text(
        json.dumps(
            {"tasks": [{"name": "内存批量任务", "path": str(csv_path)}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert (
        main(
            [
                "batch",
                "--tasks",
                str(tasks_path),
                "--config",
                str(config_path),
                "--export-dir",
                str(tmp_path / "batch_out"),
                "--history-db",
                str(history_db),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "history",
                "compare",
                "--db",
                str(history_db),
                "--baseline",
                "1",
                "--current",
                "2",
            ]
        )
        == 0
    )
    assert "历史报告对比" in capsys.readouterr().out
