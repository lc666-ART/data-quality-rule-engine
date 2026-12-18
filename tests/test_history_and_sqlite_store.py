import pandas as pd
import pytest

from quality_engine import (
    ReportHistoryStore,
    SqliteRuleStore,
    comparison_to_dataframe,
    run_engine_by_config,
)


def base_config():
    return {
        "rules": [
            {
                "rule_name": "非空",
                "rule_type": "not_null",
                "column": "a",
                "severity": "high",
            },
            {
                "rule_name": "范围",
                "rule_type": "range",
                "column": "b",
                "params": {"min": 0, "max": 10},
            },
        ]
    }


def test_sqlite_rule_store_crud(tmp_path):
    db_path = tmp_path / "rules.db"
    store = SqliteRuleStore(db_path)
    assert db_path.is_file()
    assert store.list_rules() == []

    added = store.add_rule(
        "年龄范围",
        "range",
        "age",
        {"min": 0, "max": 120},
        description="年龄",
        severity="high",
        weight=2.0,
    )
    assert added["severity"] == "high"
    assert added["weight"] == 2.0
    assert store.get_rule("年龄范围")["params"] == {"min": 0, "max": 120}
    assert store.get_rule("missing") is None

    with pytest.raises(ValueError, match="已存在"):
        store.add_rule("年龄范围", "not_null", "age")

    updated = store.update_rule("年龄范围", params={"min": 1, "max": 100}, enabled=False)
    assert updated["enabled"] is False
    assert updated["params"] == {"min": 1, "max": 100}
    assert updated["description"] == "年龄"

    renamed = store.update_rule("年龄范围", new_rule_name="年龄校验", severity="low", weight=0.5)
    assert renamed["rule_name"] == "年龄校验"
    assert store.get_rule("年龄范围") is None

    store.add_rule("邮箱", "regex", "email", {"pattern": r"^.+@.+$"})
    with pytest.raises(ValueError, match="已存在"):
        store.update_rule("邮箱", new_rule_name="年龄校验")

    reloaded = SqliteRuleStore(db_path)
    assert [r["rule_name"] for r in reloaded.list_rules()] == ["年龄校验", "邮箱"]
    assert reloaded.get_rule("年龄校验")["weight"] == 0.5
    assert reloaded.get_rule("年龄校验")["enabled"] is False

    assert reloaded.delete_rule("邮箱") is True
    assert reloaded.delete_rule("邮箱") is False
    assert [r["rule_name"] for r in reloaded.to_config()["rules"]] == ["年龄校验"]


def test_sqlite_rule_store_validation(tmp_path):
    store = SqliteRuleStore(tmp_path / "rules.db")
    with pytest.raises(ValueError, match="min 不能大于 max"):
        store.add_rule("范围", "range", "age", {"min": 10, "max": 1})
    with pytest.raises(KeyError, match="规则不存在"):
        store.update_rule("不存在", enabled=False)
    with pytest.raises(ValueError, match="无法写入 JSON"):
        store.add_rule("自定义", "custom", params={"func": lambda df: df["a"] > 0})
    assert store.list_rules() == []


def test_report_history_save_list_get_compare(tmp_path):
    store = ReportHistoryStore(tmp_path / "history.db")
    base_df = pd.DataFrame({"a": ["U1", "U2", "U3", None], "b": [1, 2, 3, 4]})
    current_df = pd.DataFrame({"a": ["U1", None, None, "U4"], "b": [1, 2, 3, 20]})
    base_report = run_engine_by_config(base_df, base_config())
    current_report = run_engine_by_config(current_df, base_config())

    id1 = store.save_run(
        base_report, "基线数据", source="base.csv", created_at="2026-01-01T10:00:00"
    )
    id2 = store.save_run(
        current_report, "当前数据", source="cur.csv", created_at="2026-01-02T10:00:00"
    )
    assert (id1, id2) == (1, 2)

    runs = store.list_runs()
    assert [run["id"] for run in runs] == [2, 1]
    assert store.list_runs(limit=1)[0]["dataset_name"] == "当前数据"
    assert store.list_runs(limit=0) == []
    assert runs[1]["quality_score"] == 87.5
    assert runs[1]["quality_level"] == "良好"
    assert runs[0]["quality_score"] == 62.5
    assert runs[0]["quality_level"] == "较差"
    assert store.get_run(999) is None

    run1 = store.get_run(id1)
    assert len(run1["summary"]) == 2
    assert run1["summary"][0]["rule_name"] == "非空"
    assert run1["summary"][0]["severity"] == "high"

    comparison = store.compare_runs(id1, id2)
    assert comparison["baseline"]["id"] == id1
    assert comparison["current"]["id"] == id2
    assert comparison["score_delta"] == -25.0
    assert comparison["invalid_row_delta"] == 2
    assert comparison["total_invalid_records_delta"] == 2

    rules = {rule["rule_name"]: rule for rule in comparison["rules"]}
    assert rules["非空"]["status"] == "regressed"
    assert rules["非空"]["baseline_pass_rate"] == 0.75
    assert rules["非空"]["current_pass_rate"] == 0.5
    assert rules["非空"]["pass_rate_delta"] == -0.25
    assert rules["非空"]["invalid_count_delta"] == 1
    assert rules["范围"]["status"] == "regressed"
    assert rules["范围"]["invalid_count_delta"] == 1

    diff_df = comparison_to_dataframe(comparison)
    assert list(diff_df.columns) == [
        "rule_name",
        "baseline_pass_rate",
        "current_pass_rate",
        "pass_rate_delta",
        "baseline_invalid_count",
        "current_invalid_count",
        "invalid_count_delta",
        "status",
    ]
    assert len(diff_df) == 2


def test_report_history_compare_added_and_removed_rules(tmp_path):
    store = ReportHistoryStore(tmp_path / "history.db")
    df = pd.DataFrame({"a": ["x", None, "y"], "b": [1, 2, 3]})
    base_report = run_engine_by_config(df, base_config())
    changed_report = run_engine_by_config(
        df,
        {
            "rules": [
                {"rule_name": "非空", "rule_type": "not_null", "column": "a"},
                {"rule_name": "b唯一", "rule_type": "unique", "column": "b"},
            ]
        },
    )
    id1 = store.save_run(base_report, "r1")
    id2 = store.save_run(changed_report, "r2")
    comparison = store.compare_runs(id1, id2)
    rules = {rule["rule_name"]: rule for rule in comparison["rules"]}
    assert rules["非空"]["status"] == "unchanged"
    assert rules["范围"]["status"] == "removed"
    assert rules["范围"]["current_pass_rate"] is None
    assert rules["范围"]["pass_rate_delta"] is None
    assert rules["b唯一"]["status"] == "added"
    assert rules["b唯一"]["baseline_pass_rate"] is None
    assert rules["b唯一"]["pass_rate_delta"] is None


def test_report_history_errors(tmp_path):
    store = ReportHistoryStore(tmp_path / "history.db")
    with pytest.raises(ValueError, match="历史记录不存在"):
        store.compare_runs(1, 2)
    with pytest.raises(TypeError, match="QualityReport"):
        store.save_run("not report", "x")
