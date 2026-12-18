import io
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from streamlit_app import (
    build_pass_rate_chart,
    list_excel_sheet_names,
    read_uploaded_bytes,
)

APP_PATH = Path(__file__).resolve().parent.parent / "streamlit_app.py"
PROJECT_ROOT = APP_PATH.parent


def _build_temp_app(tmp_path: Path) -> Path:
    app_dir = tmp_path / "app"
    (app_dir / "configs").mkdir(parents=True)
    (app_dir / "sample_data").mkdir()
    shutil.copy(APP_PATH, app_dir / "streamlit_app.py")
    shutil.copy(
        PROJECT_ROOT / "sample_data" / "users.csv",
        app_dir / "sample_data" / "users.csv",
    )
    rules = {
        "rules": [
            {
                "rule_name": "用户ID非空校验",
                "rule_type": "not_null",
                "column": "user_id",
                "params": {},
            },
            {
                "rule_name": "年龄范围校验",
                "rule_type": "range",
                "column": "age",
                "params": {"min": 0, "max": 120},
            },
        ]
    }
    (app_dir / "configs" / "rules.json").write_text(
        json.dumps(rules, ensure_ascii=False), encoding="utf-8"
    )
    return app_dir


def test_streamlit_app_renders_sample_report():
    app = AppTest.from_file(str(APP_PATH), default_timeout=30)
    app.run()
    assert not app.exception
    assert "数据质量校验规则引擎" in [title.value for title in app.title]

    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["总数据量"] == "5"
    assert metrics["异常数据量"] == "4"
    assert metrics["异常记录数"] == "9"
    assert metrics["质量评分"] == "70.00"
    assert metrics["质量等级"] == "一般"

    # 规则汇总表、异常明细表与规则管理表均已渲染
    assert len(app.dataframe) >= 3
    assert any("规则名称" in df.value.columns for df in app.dataframe)
    assert any("原始行号" in df.value.columns for df in app.dataframe)
    assert any("启用" in df.value.columns for df in app.dataframe)

    # 质量洞察横幅与通过率图表已渲染
    assert any("quality-banner" in md.value and "整体数据质量" in md.value for md in app.markdown)
    assert len(app.get("plotly_chart")) >= 1


def test_streamlit_app_rule_management_flow(tmp_path):
    app_dir = _build_temp_app(tmp_path)
    app = AppTest.from_file(str(app_dir / "streamlit_app.py"), default_timeout=30)
    app.run()
    assert not app.exception

    rules_file = app_dir / "configs" / "rules.json"
    saved_rules = json.loads(rules_file.read_text(encoding="utf-8"))["rules"]
    assert [r["rule_name"] for r in saved_rules] == ["用户ID非空校验", "年龄范围校验"]

    # 新增枚举规则
    app.text_input(key="new_rule_name").input("性别枚举校验")
    app.text_input(key="new_rule_column").input("gender")
    app.selectbox(key="new_rule_type").select("enum")
    app.run()
    app.text_input(key="new_rule_values").input("男,女")
    app.button(key="btn_add_rule").click()
    app.run()
    assert not app.exception
    saved_rules = json.loads(rules_file.read_text(encoding="utf-8"))["rules"]
    assert [r["rule_name"] for r in saved_rules] == [
        "用户ID非空校验",
        "年龄范围校验",
        "性别枚举校验",
    ]
    assert saved_rules[-1]["params"] == {"values": ["男", "女"]}

    # 停用规则
    app.selectbox(key="manage_rule_name").select("年龄范围校验")
    app.run()
    app.button(key="btn_toggle_rule").click()
    app.run()
    assert not app.exception
    saved_rules = json.loads(rules_file.read_text(encoding="utf-8"))["rules"]
    assert saved_rules[1]["enabled"] is False

    # 编辑规则：改名并调整范围参数
    app.text_input(key="edit_name_年龄范围校验").input("年龄区间校验")
    app.text_input(key="edit_年龄范围校验_min").input("1")
    app.text_input(key="edit_年龄范围校验_max").input("100")
    app.button(key="btn_save_rule_年龄范围校验").click()
    app.run()
    assert not app.exception
    saved_rules = json.loads(rules_file.read_text(encoding="utf-8"))["rules"]
    assert [r["rule_name"] for r in saved_rules] == [
        "用户ID非空校验",
        "年龄区间校验",
        "性别枚举校验",
    ]
    assert saved_rules[1]["params"] == {"min": 1, "max": 100}
    assert saved_rules[1]["enabled"] is False

    # 删除规则
    app.selectbox(key="manage_rule_name").select("性别枚举校验")
    app.run()
    app.button(key="btn_delete_rule").click()
    app.run()
    assert not app.exception
    saved_rules = json.loads(rules_file.read_text(encoding="utf-8"))["rules"]
    assert [r["rule_name"] for r in saved_rules] == ["用户ID非空校验", "年龄区间校验"]


def test_streamlit_app_add_cross_field_rule(tmp_path):
    app_dir = _build_temp_app(tmp_path)
    users_path = app_dir / "sample_data" / "users.csv"
    users_df = pd.read_csv(users_path)
    users_df["score"] = [88, 92, 75, 101, 60]
    users_df.to_csv(users_path, index=False, encoding="utf-8-sig")

    app = AppTest.from_file(str(app_dir / "streamlit_app.py"), default_timeout=30)
    app.run()
    assert not app.exception

    app.text_input(key="new_rule_name").input("年龄不大于成绩")
    app.selectbox(key="new_rule_type").select("cross_field")
    app.run()
    app.text_input(key="new_rule_left").input("age")
    app.text_input(key="new_rule_right").input("score")
    app.selectbox(key="new_rule_operator").select("<=")
    app.selectbox(key="new_rule_severity").select("high")
    app.number_input(key="new_rule_weight").set_value(2.0)
    app.button(key="btn_add_rule").click()
    app.run()
    assert not app.exception

    saved_rules = json.loads((app_dir / "configs" / "rules.json").read_text(encoding="utf-8"))[
        "rules"
    ]
    added = saved_rules[-1]
    assert added["rule_name"] == "年龄不大于成绩"
    assert added["rule_type"] == "cross_field"
    assert added["column"] is None
    assert added["params"]["left"] == "age"
    assert added["params"]["right"] == "score"
    assert added["params"]["operator"] == "<="
    assert added["params"]["value_type"] == "number"
    assert added["severity"] == "high"
    assert added["weight"] == 2.0


def test_upload_reading_helpers():
    df = pd.DataFrame({"name": ["张三", "李四"], "age": [20, 30]})

    csv_bytes = df.to_csv(index=False).encode("utf-8")
    assert read_uploaded_bytes("data.csv", csv_bytes)["name"].tolist() == ["张三", "李四"]

    gbk_bytes = df.to_csv(index=False).encode("gbk")
    assert read_uploaded_bytes("data.csv", gbk_bytes)["name"].tolist() == ["张三", "李四"]

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="用户")
        pd.DataFrame({"x": [1]}).to_excel(writer, index=False, sheet_name="备用")
    excel_bytes = buffer.getvalue()
    assert list_excel_sheet_names(excel_bytes) == ["用户", "备用"]
    parsed_sheet = read_uploaded_bytes("data.xlsx", excel_bytes, sheet_name="备用")
    assert parsed_sheet.columns.tolist() == ["x"]

    with pytest.raises(ValueError, match="不支持的文件格式"):
        read_uploaded_bytes("data.txt", b"abc")


def test_build_pass_rate_chart():
    summary_df = pd.DataFrame(
        {"rule_name": ["规则A", "规则B", "规则C"], "pass_rate": [1.0, 0.8, 0.5]}
    )
    figure = build_pass_rate_chart(summary_df)
    bars = figure.data[0]
    assert list(bars.y) == ["规则C", "规则B", "规则A"]
    assert list(bars.x) == [50.0, 80.0, 100.0]
    assert list(bars.marker.color) == ["#EF4444", "#F59E0B", "#10B981"]
