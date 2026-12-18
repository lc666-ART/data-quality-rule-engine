import pandas as pd
import pytest

from quality_engine import DataQualityRuleEngine, Rule, RuleStore


def test_weighted_quality_score():
    df = pd.DataFrame({"a": [1, None, None, None], "b": [1, 2, 3, 4]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("非空", "not_null", "a", weight=1.0)
    engine.add_rule("范围", "range", "b", {"min": 0, "max": 10}, weight=3.0)
    report = engine.execute()
    assert report.results[0].pass_rate == 0.25
    assert report.results[1].pass_rate == 1.0
    # (0.25 * 1 + 1.0 * 3) / 4 * 100 = 81.25
    assert report.get_quality_score() == 81.25
    assert report.get_quality_level() == "一般"
    summary = report.to_dataframe()
    assert summary["weight"].tolist() == [1.0, 3.0]
    assert summary["severity"].tolist() == ["medium", "medium"]


@pytest.mark.parametrize(
    "severity, weight, match",
    [
        ("urgent", 1.0, "severity"),
        ("medium", 0, "weight"),
        ("medium", -1, "weight"),
        ("medium", True, "weight"),
        ("medium", float("inf"), "weight"),
    ],
)
def test_rule_severity_and_weight_validation(severity, weight, match):
    df = pd.DataFrame({"a": [1]})
    with pytest.raises(ValueError, match=match):
        DataQualityRuleEngine(df).add_rule(
            "规则", "not_null", "a", severity=severity, weight=weight
        )


def test_date_rule():
    df = pd.DataFrame({"d": ["2024-01-01", "2024-02-30", "not-a-date", None, "2024/03/05"]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("日期格式", "date", "d", {"format": "%Y-%m-%d"})
    report = engine.execute()
    result = report.results[0]
    assert result.invalid_rows.index.tolist() == [1, 2, 3, 4]
    assert result.message == "字段 d 存在日期格式不合法的数据"


def test_date_rule_custom_format():
    df = pd.DataFrame({"d": ["05/03/2024", "2024-03-05"]})
    report = (
        DataQualityRuleEngine(df).add_rule("日期", "date", "d", {"format": "%d/%m/%Y"}).execute()
    )
    assert report.results[0].invalid_rows.index.tolist() == [1]


def test_date_rule_invalid_format():
    df = pd.DataFrame({"d": ["2024-01-01"]})
    for invalid_format in ("%Y-%m-%d %", "%Q", "%Y-%m-%d %H:%M:%S %"):
        with pytest.raises(ValueError, match="日期格式无效"):
            DataQualityRuleEngine(df).add_rule("日期", "date", "d", {"format": invalid_format})


def test_cross_field_numeric():
    df = pd.DataFrame(
        {
            "start": [1, 5, 10, None, "abc"],
            "end": [2, 5, 9, 10, 20],
        }
    )
    engine = DataQualityRuleEngine(df)
    engine.add_rule(
        "结束不小于开始",
        "cross_field",
        params={"left": "end", "right": "start", "operator": ">="},
    )
    report = engine.execute()
    result = report.results[0]
    # 第 2 行 9 >= 10 不成立；第 3 行有空值跳过；第 4 行 "abc" 无法解析为数值
    assert result.invalid_rows.index.tolist() == [2, 4]
    assert result.column is None
    assert result.message == "字段 end 与 start 不满足 >= 约束"


def test_cross_field_date():
    df = pd.DataFrame(
        {
            "start_date": ["2024-01-01", "2024-03-01", "2024-01-01", None],
            "end_date": ["2024-02-01", "2024-02-01", "bad-date", "2024-01-05"],
        }
    )
    engine = DataQualityRuleEngine(df)
    engine.add_rule(
        "日期先后",
        "cross_field",
        params={
            "left": "end_date",
            "right": "start_date",
            "operator": ">=",
            "value_type": "date",
            "format": "%Y-%m-%d",
        },
    )
    report = engine.execute()
    assert report.results[0].invalid_rows.index.tolist() == [1, 2]


def test_cross_field_operators():
    df = pd.DataFrame({"a": [1, 2, 3], "b": [1, 1, 1]})
    report = (
        DataQualityRuleEngine(df)
        .add_rule("相等", "cross_field", params={"left": "a", "right": "b", "operator": "=="})
        .execute()
    )
    assert report.results[0].invalid_rows.index.tolist() == [1, 2]


@pytest.mark.parametrize(
    "params, match",
    [
        ({}, "left"),
        ({"left": "a"}, "right"),
        ({"left": "a", "right": "b"}, "operator"),
        (
            {"left": "a", "right": "b", "operator": ">=", "value_type": "text"},
            "value_type",
        ),
    ],
)
def test_cross_field_validation(params, match):
    df = pd.DataFrame({"a": [1], "b": [2]})
    with pytest.raises(ValueError, match=match):
        DataQualityRuleEngine(df).add_rule("跨字段", "cross_field", params=params)


def test_cross_field_missing_referenced_column():
    df = pd.DataFrame({"a": [1]})
    with pytest.raises(ValueError, match="字段不存在"):
        DataQualityRuleEngine(df).add_rule(
            "跨字段",
            "cross_field",
            params={"left": "a", "right": "b", "operator": "<="},
        )


def test_rule_to_dict_includes_severity_weight():
    rule = Rule("范围", "range", "age", {"min": 0, "max": 120}, severity="high", weight=2.5)
    data = rule.to_dict()
    assert data["severity"] == "high"
    assert data["weight"] == 2.5
    restored = Rule.from_dict(data)
    assert restored.severity == "high"
    assert restored.weight == 2.5

    # 兼容旧配置：未提供时使用默认严重级别与权重
    legacy = Rule.from_dict({"rule_name": "非空", "rule_type": "not_null", "column": "a"})
    assert legacy.severity == "medium"
    assert legacy.weight == 1.0


def test_builtin_rule_message_override():
    df = pd.DataFrame({"v": [None]})
    report = (
        DataQualityRuleEngine(df).add_rule("非空", "not_null", "v", {"message": "v 必填"}).execute()
    )
    assert report.results[0].message == "v 必填"


def test_rule_store_persists_severity_and_weight(tmp_path):
    store = RuleStore(tmp_path / "rules.json")
    store.add_rule("非空", "not_null", "a", severity="critical", weight=3.0)
    reloaded = RuleStore(tmp_path / "rules.json")
    rule = reloaded.get_rule("非空")
    assert rule["severity"] == "critical"
    assert rule["weight"] == 3.0

    updated = reloaded.update_rule("非空", severity="low", weight=0.5)
    assert updated["severity"] == "low"
    assert updated["weight"] == 0.5
    assert RuleStore(tmp_path / "rules.json").get_rule("非空")["weight"] == 0.5
