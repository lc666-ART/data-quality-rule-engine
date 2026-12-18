import pandas as pd
import pytest

from quality_engine import (
    DataQualityRuleEngine,
    QualityReport,
    RuleResult,
    run_engine_by_config,
)


@pytest.fixture
def doc_df():
    return pd.DataFrame(
        {
            "user_id": ["U001", "U002", "U002", None, "U004"],
            "age": [20, 35, 200, -3, 22],
            "gender": ["男", "女", "未知", "男", "其他"],
            "email": [
                "a@example.com",
                "b@example.com",
                "invalid_email",
                "d@example.com",
                "e@example.com",
            ],
            "score": [88, 92, 75, 101, 60],
        }
    )


@pytest.fixture
def doc_config():
    return {
        "rules": [
            {"rule_name": "用户ID非空校验", "rule_type": "not_null", "column": "user_id"},
            {"rule_name": "用户ID唯一校验", "rule_type": "unique", "column": "user_id"},
            {
                "rule_name": "年龄范围校验",
                "rule_type": "range",
                "column": "age",
                "params": {"min": 0, "max": 120},
            },
            {
                "rule_name": "性别枚举校验",
                "rule_type": "enum",
                "column": "gender",
                "params": {"values": ["男", "女"]},
            },
            {
                "rule_name": "邮箱格式校验",
                "rule_type": "regex",
                "column": "email",
                "params": {"pattern": r"^[\w\.-]+@[\w\.-]+\.\w+$"},
            },
            {
                "rule_name": "成绩范围校验",
                "rule_type": "range",
                "column": "score",
                "params": {"min": 0, "max": 100},
            },
        ]
    }


def test_doc_example_summary(doc_df, doc_config):
    report = run_engine_by_config(doc_df, doc_config)
    summary = report.to_dataframe()
    assert summary["rule_name"].tolist() == [
        "用户ID非空校验",
        "用户ID唯一校验",
        "年龄范围校验",
        "性别枚举校验",
        "邮箱格式校验",
        "成绩范围校验",
    ]
    assert summary["total_rows"].tolist() == [5] * 6
    assert summary["invalid_count"].tolist() == [1, 2, 2, 2, 1, 1]
    assert summary["pass_rate"].tolist() == [0.8, 0.6, 0.6, 0.6, 0.8, 0.8]
    assert summary["message"].tolist() == [
        "字段 user_id 存在空值",
        "字段 user_id 存在重复值",
        "字段 age 存在超出范围的数据",
        "字段 gender 存在不在允许范围内的数据",
        "字段 email 存在不符合正则格式的数据",
        "字段 score 存在超出范围的数据",
    ]
    assert report.total_rows == 5
    assert report.total_invalid_records == 9
    assert report.invalid_row_count == 4
    assert report.get_quality_score() == 70.0
    assert report.get_quality_level() == "一般"


def test_doc_example_invalid_rows(doc_df, doc_config):
    report = run_engine_by_config(doc_df, doc_config)
    invalid = report.get_all_invalid_rows()
    assert len(invalid) == 9
    assert list(invalid.columns[:3]) == ["rule_name", "rule_type", "row_index"]
    assert invalid["row_index"].tolist() == [3, 1, 2, 2, 3, 2, 4, 2, 3]
    not_null_detail = invalid[invalid["rule_name"] == "用户ID非空校验"]
    assert not_null_detail["row_index"].tolist() == [3]
    assert report.results[0].invalid_rows.index.tolist() == [3]


def test_rule_result_pass_rate():
    empty_rows = pd.DataFrame(columns=["a"])
    empty_result = RuleResult("r", "not_null", "a", 0, 0, empty_rows, "msg")
    assert empty_result.pass_rate == 0.0
    assert empty_result.passed_count == 0
    normal_result = RuleResult("r", "not_null", "a", 4, 1, empty_rows, "msg")
    assert normal_result.pass_rate == 0.75
    assert normal_result.passed_count == 3


def test_empty_dataframe():
    df = pd.DataFrame({"a": pd.Series([], dtype=object), "b": pd.Series([], dtype=float)})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("非空", "not_null", "a")
    engine.add_rule("唯一", "unique", "a")
    engine.add_rule("范围", "range", "b", {"min": 0, "max": 10})
    engine.add_rule("正则", "regex", "a", {"pattern": r"^x$"})
    engine.add_rule("枚举", "enum", "a", {"values": ["x"]})
    engine.add_rule("自定义", "custom", params={"func": lambda d: pd.Series([], dtype=bool)})
    report = engine.execute()
    assert len(report.results) == 6
    assert all(
        r.total_rows == 0 and r.invalid_count == 0 and r.pass_rate == 0.0 for r in report.results
    )
    assert report.invalid_row_count == 0
    assert report.total_invalid_records == 0
    assert report.get_quality_score() == 0.0
    assert report.get_all_invalid_rows().empty


def test_not_null_and_unique():
    df = pd.DataFrame({"uid": ["A", "A", "B", None, None]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("非空", "not_null", "uid")
    engine.add_rule("唯一", "unique", "uid")
    report = engine.execute()
    not_null, unique = report.results
    assert not_null.invalid_count == 2
    assert not_null.invalid_rows.index.tolist() == [3, 4]
    # 唯一校验忽略空值，重复的 A 两行都被标记
    assert unique.invalid_count == 2
    assert unique.invalid_rows.index.tolist() == [0, 1]


def test_range_variants():
    df = pd.DataFrame({"age": [0, 18, 120, 121, -1, None, "abc", "30"]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("年龄", "range", "age", {"min": 0, "max": 120})
    report = engine.execute()
    result = report.results[0]
    # 121、-1 越界；None 与 "abc" 无法转数值；0/18/120/"30" 合法
    assert result.invalid_rows.index.tolist() == [3, 4, 5, 6]
    assert result.invalid_count == 4


def test_range_open_bounds():
    df = pd.DataFrame({"v": [1, 5, 10]})
    min_report = DataQualityRuleEngine(df).add_rule("min", "range", "v", {"min": 5}).execute()
    assert min_report.results[0].invalid_rows.index.tolist() == [0]
    max_report = DataQualityRuleEngine(df).add_rule("max", "range", "v", {"max": 5}).execute()
    assert max_report.results[0].invalid_rows.index.tolist() == [2]


def test_range_nullable_dtype():
    df = pd.DataFrame({"age": pd.array([10, None, 200], dtype="Int64")})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("年龄", "range", "age", {"min": 0, "max": 120})
    report = engine.execute()
    assert report.results[0].invalid_rows.index.tolist() == [1, 2]


def test_regex():
    df = pd.DataFrame(
        {
            "email": ["a@example.com", "bad", None, "b@test.cn"],
            "code": [123, 456, 789, 10],
        }
    )
    engine = DataQualityRuleEngine(df)
    engine.add_rule("邮箱", "regex", "email", {"pattern": r"^[\w\.-]+@[\w\.-]+\.\w+$"})
    engine.add_rule("编码", "regex", "code", {"pattern": r"^\d{3}$"})
    report = engine.execute()
    email_result, code_result = report.results
    assert email_result.invalid_rows.index.tolist() == [1]
    assert code_result.invalid_rows.index.tolist() == [3]


def test_enum():
    df = pd.DataFrame({"gender": ["男", "女", "未知", None]})
    report = (
        DataQualityRuleEngine(df)
        .add_rule("性别", "enum", "gender", {"values": ["男", "女"]})
        .execute()
    )
    assert report.results[0].invalid_rows.index.tolist() == [2]


def test_custom_rule():
    df = pd.DataFrame({"a": [1, 2, 3], "b": [1, 2, 1]})

    def inconsistent(frame):
        return frame["a"] != frame["b"]

    report = (
        DataQualityRuleEngine(df)
        .add_rule(
            "一致性",
            "custom",
            params={"func": inconsistent, "message": "a 与 b 不一致"},
        )
        .execute()
    )
    result = report.results[0]
    assert result.column is None
    assert result.invalid_count == 1
    assert result.invalid_rows.index.tolist() == [2]
    assert result.message == "a 与 b 不一致"


def test_custom_rule_na_mask_and_default_message():
    df = pd.DataFrame({"v": [0, 1, 2]})

    def mask_with_na(_):
        return pd.Series([False, pd.NA, True], dtype="boolean")

    report = (
        DataQualityRuleEngine(df)
        .add_rule("自定义", "custom", params={"func": mask_with_na})
        .execute()
    )
    assert report.results[0].invalid_rows.index.tolist() == [2]
    assert report.results[0].message == "自定义规则检测异常"


def test_custom_rule_positional_reindex():
    df = pd.DataFrame({"v": [1, 2, 3]}, index=[10, 20, 30])
    report = (
        DataQualityRuleEngine(df)
        .add_rule("自定义", "custom", params={"func": lambda d: pd.Series([False, True, False])})
        .execute()
    )
    assert report.results[0].invalid_rows.index.tolist() == [20]


def test_custom_rule_runtime_errors():
    df = pd.DataFrame({"v": [1, 2]})
    with pytest.raises(ValueError, match="func"):
        DataQualityRuleEngine(df).add_rule("自定义", "custom")
    with pytest.raises(TypeError, match="执行失败"):
        DataQualityRuleEngine(df).add_rule(
            "自定义", "custom", params={"func": lambda d: [True, False]}
        ).execute()
    with pytest.raises(ValueError, match="执行失败"):
        DataQualityRuleEngine(df).add_rule(
            "自定义", "custom", params={"func": lambda d: pd.Series([True])}
        ).execute()


@pytest.mark.parametrize(
    "kwargs, match",
    [
        (dict(rule_name="", rule_type="not_null", column="v"), "rule_name"),
        (dict(rule_name="x", rule_type="unknown", column="v"), "不支持的校验规则类型"),
        (dict(rule_name="x", rule_type="not_null"), "必须指定校验字段"),
        (dict(rule_name="x", rule_type="range", column="v"), "至少需要提供"),
        (
            dict(rule_name="x", rule_type="range", column="v", params={"min": 10, "max": 1}),
            "min 不能大于 max",
        ),
        (
            dict(rule_name="x", rule_type="range", column="v", params={"min": "a"}),
            "必须是数字",
        ),
        (dict(rule_name="x", rule_type="regex", column="v"), "pattern"),
        (
            dict(rule_name="x", rule_type="regex", column="v", params={"pattern": "("}),
            "正则表达式无效",
        ),
        (dict(rule_name="x", rule_type="enum", column="v"), "values"),
        (
            dict(rule_name="x", rule_type="enum", column="v", params={"values": []}),
            "values",
        ),
        (dict(rule_name="x", rule_type="not_null", column="missing"), "字段不存在"),
        (dict(rule_name="x", rule_type="not_null", column="v", params="bad"), "params 必须是字典"),
    ],
)
def test_rule_validation_errors(kwargs, match):
    df = pd.DataFrame({"v": [1, 2, 3]})
    with pytest.raises(ValueError, match=match):
        DataQualityRuleEngine(df).add_rule(**kwargs)


def test_disabled_rule_skipped():
    df = pd.DataFrame({"v": [1, None]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("非空", "not_null", "v", enabled=False)
    engine.add_rule("范围", "range", "v", {"min": 0, "max": 10})
    report = engine.execute()
    assert [r.rule_name for r in report.results] == ["范围"]
    assert report.results[0].invalid_count == 1


def test_engine_rejects_non_dataframe():
    with pytest.raises(TypeError):
        DataQualityRuleEngine([1, 2, 3])


def test_engine_rejects_duplicate_rule_names():
    df = pd.DataFrame({"v": [1, 2]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("非空", "not_null", "v")
    with pytest.raises(ValueError, match="规则名称已存在"):
        engine.add_rule("非空", "range", "v", {"min": 0, "max": 10})


def test_execute_resets_report():
    df = pd.DataFrame({"v": [1, None]})
    engine = DataQualityRuleEngine(df).add_rule("非空", "not_null", "v")
    first = engine.execute()
    second = engine.execute()
    assert first is not second
    assert len(first.results) == 1
    assert len(second.results) == 1


def test_engine_detects_unknown_rule_type_if_tampered():
    df = pd.DataFrame({"v": [1]})
    engine = DataQualityRuleEngine(df)
    engine.add_rule("ok", "not_null", "v")
    engine.rules[0].rule_type = "unknown"
    with pytest.raises(ValueError, match="不支持的校验规则类型"):
        engine.execute()


def test_report_empty_dataframe_columns_and_score():
    report = QualityReport()
    empty_summary = report.to_dataframe()
    assert empty_summary.empty
    assert list(empty_summary.columns) == [
        "rule_name",
        "rule_type",
        "column",
        "total_rows",
        "invalid_count",
        "pass_rate",
        "message",
        "severity",
        "weight",
    ]
    assert report.get_quality_score() == 0.0
    assert report.get_quality_level() == "无数据"
    assert report.get_all_invalid_rows().empty


def test_invalid_rows_with_conflicting_columns():
    df = pd.DataFrame({"rule_name": ["r1", "r2"], "row_index": [100, 200], "age": [10, 200]})
    report = (
        DataQualityRuleEngine(df)
        .add_rule("年龄范围", "range", "age", {"min": 0, "max": 120})
        .execute()
    )
    invalid = report.get_all_invalid_rows()
    assert len(invalid) == 1
    assert invalid.loc[0, "rule_name"] == "年龄范围"
    assert invalid.loc[0, "row_index"] == 1
    assert invalid.loc[0, "age"] == 200
