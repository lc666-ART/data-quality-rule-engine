"""数据质量校验规则引擎可视化页面（Streamlit）。

启动方式：
    streamlit run streamlit_app.py
"""

from __future__ import annotations

import html
import io
import json
from pathlib import Path
from typing import Any, Optional, Union

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from quality_engine.config_loader import run_engine_by_config
from quality_engine.report import QualityReport
from quality_engine.rule_store import RuleStore
from quality_engine.rules import SEVERITY_LABELS, SEVERITY_LEVELS, SUPPORTED_RULE_TYPES

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_RULES_PATH = BASE_DIR / "configs" / "rules.json"
SAMPLE_DATA_PATH = BASE_DIR / "sample_data" / "users.csv"
UI_RULE_TYPES = ["not_null", "unique", "range", "regex", "enum", "date", "cross_field"]
RULE_TYPE_LABELS = {
    "not_null": "非空",
    "unique": "唯一",
    "range": "范围",
    "regex": "正则",
    "enum": "枚举",
    "date": "日期格式",
    "cross_field": "跨字段",
    "custom": "自定义",
}

GLOBAL_CSS = """
<style>
:root {
    --qe-primary: #2563EB;
    --qe-text: #0F172A;
    --qe-muted: #64748B;
    --qe-border: #E2E8F0;
}
.stApp {
    background:
        radial-gradient(1100px 420px at 12% -8%, #DBEAFE 0%, rgba(219, 234, 254, 0) 60%),
        linear-gradient(180deg, #F4F7FC 0%, #F8FAFC 100%);
}
.block-container {
    max-width: 1240px;
    padding-top: 2rem;
    padding-bottom: 3rem;
}
header[data-testid="stHeader"] { background: transparent; }
div[data-testid="stToolbar"] { display: none; }
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
h1 {
    color: #0F172A !important;
    font-weight: 800 !important;
    font-size: 2.05rem !important;
    letter-spacing: -0.02em;
    margin-bottom: 0.1rem !important;
}
h3 {
    font-size: 1.08rem !important;
    font-weight: 700 !important;
    color: #0F172A;
    padding-left: 10px;
    border-left: 4px solid #2563EB;
    line-height: 1.35 !important;
    margin: 0.35rem 0 0.75rem 0 !important;
}
section[data-testid="stSidebar"] {
    background: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}
section[data-testid="stSidebar"] .block-container { padding-top: 1.5rem; }
section[data-testid="stSidebar"] h3 {
    border-left: none;
    padding-left: 0;
    font-size: 0.96rem !important;
    color: #334155;
    margin: 1rem 0 0.5rem 0 !important;
}
.hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 0.35rem 0 1.15rem 0;
}
.hero-badge {
    padding: 3px 11px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    color: #1D4ED8;
    background: #EFF6FF;
    border: 1px solid #BFDBFE;
}
div[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-top: 3px solid #BFDBFE;
    border-radius: 14px;
    padding: 14px 16px 12px 16px;
    box-shadow: 0 8px 22px rgba(15, 23, 42, 0.045);
}
div[data-testid="stHorizontalBlock"] > div:nth-child(1) div[data-testid="stMetric"] { border-top-color: #2563EB; }
div[data-testid="stHorizontalBlock"] > div:nth-child(2) div[data-testid="stMetric"] { border-top-color: #F59E0B; }
div[data-testid="stHorizontalBlock"] > div:nth-child(3) div[data-testid="stMetric"] { border-top-color: #8B5CF6; }
div[data-testid="stHorizontalBlock"] > div:nth-child(4) div[data-testid="stMetric"] { border-top-color: #0EA5E9; }
div[data-testid="stHorizontalBlock"] > div:nth-child(5) div[data-testid="stMetric"] { border-top-color: #10B981; }
div[data-testid="stMetric"] label p {
    color: #64748B !important;
    font-size: 0.83rem !important;
    font-weight: 600;
}
div[data-testid="stMetricValue"] {
    font-size: 1.68rem !important;
    font-weight: 700 !important;
    color: #0F172A;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0 !important;
    border-radius: 16px !important;
    box-shadow: 0 8px 22px rgba(15, 23, 42, 0.035);
}
div[data-baseweb="tab-list"] {
    gap: 6px;
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 5px;
    width: fit-content;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.03);
}
div[data-baseweb="tab-list"] button[data-baseweb="tab"] {
    height: auto;
    padding: 7px 20px;
    border-radius: 8px;
    font-weight: 600;
    color: #475569;
    background: transparent;
}
div[data-baseweb="tab-list"] button[data-baseweb="tab"][aria-selected="true"] {
    background: #EFF6FF;
    color: #1D4ED8;
}
div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"] { display: none; }
div[data-testid="stDataFrame"] {
    border-radius: 12px;
    overflow: hidden;
    border: 1px solid #E2E8F0;
}
div[data-testid="stButton"] > button,
div[data-testid="stDownloadButton"] > button {
    border-radius: 10px;
    font-weight: 600;
}
div[data-testid="stAlert"] { border-radius: 12px; }
.quality-banner {
    display: flex;
    align-items: center;
    gap: 18px;
    padding: 16px 20px;
    border-radius: 16px;
    margin: 14px 0 6px 0;
    border: 1px solid transparent;
}
.quality-banner.excellent { background: linear-gradient(90deg, #ECFDF5, #F0FDF4); border-color: #A7F3D0; }
.quality-banner.good { background: linear-gradient(90deg, #EFF6FF, #F0F9FF); border-color: #BFDBFE; }
.quality-banner.warning { background: linear-gradient(90deg, #FFFBEB, #FEFCE8); border-color: #FDE68A; }
.quality-banner.danger { background: linear-gradient(90deg, #FEF2F2, #FFF1F2); border-color: #FECACA; }
.quality-banner-score {
    font-size: 2rem;
    font-weight: 800;
    line-height: 1;
    color: #0F172A;
    white-space: nowrap;
}
.quality-banner-score span {
    font-size: 0.85rem;
    font-weight: 600;
    color: #64748B;
    margin-left: 2px;
}
.quality-banner-title {
    font-size: 1rem;
    font-weight: 700;
    color: #0F172A;
    margin-bottom: 2px;
}
.quality-banner-desc {
    font-size: 0.87rem;
    color: #475569;
    line-height: 1.5;
}
.side-card {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 10px 14px;
    margin-bottom: 8px;
}
.side-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    font-size: 0.85rem;
    color: #475569;
    padding: 3px 0;
}
.side-row strong { color: #0F172A; }
.grade-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    display: inline-block;
    flex: none;
}
</style>
"""


def read_uploaded_bytes(
    file_name: str,
    raw_bytes: bytes,
    sheet_name: Optional[Union[str, int]] = 0,
) -> pd.DataFrame:
    """按文件后缀解析上传文件字节内容。"""
    suffix = Path(file_name).suffix.lower()
    if suffix == ".csv":
        for encoding in ("utf-8-sig", "gb18030", "gbk"):
            try:
                return pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("CSV 文件编码无法识别，请使用 UTF-8 或 GBK 编码")
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(io.BytesIO(raw_bytes), sheet_name=sheet_name)
    raise ValueError(f"不支持的文件格式: {suffix}，请上传 .csv 或 .xlsx 文件")


def read_uploaded_file(
    uploaded_file: Any, sheet_name: Optional[Union[str, int]] = 0
) -> pd.DataFrame:
    return read_uploaded_bytes(uploaded_file.name, uploaded_file.getvalue(), sheet_name)


def list_excel_sheet_names(raw_bytes: bytes) -> list[str]:
    with pd.ExcelFile(io.BytesIO(raw_bytes)) as workbook:
        return list(workbook.sheet_names)


def build_excel_bytes(summary_df: pd.DataFrame, invalid_df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="规则汇总")
        invalid_df.to_excel(writer, index=False, sheet_name="异常明细")
    return buffer.getvalue()


def parse_number_input(text: str, label: str) -> Optional[Union[int, float]]:
    text = text.strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{label}必须是数字") from exc
    return int(number) if number.is_integer() else number


def build_pass_rate_chart(summary_df: pd.DataFrame) -> go.Figure:
    plot_df = summary_df[["rule_name", "pass_rate"]].copy()
    plot_df["percentage"] = (plot_df["pass_rate"] * 100).round(1)
    plot_df = plot_df.sort_values("percentage", ascending=True)

    def color_for(value: float) -> str:
        if value >= 95:
            return "#10B981"
        if value >= 85:
            return "#3B82F6"
        if value >= 70:
            return "#F59E0B"
        return "#EF4444"

    colors = [color_for(value) for value in plot_df["percentage"]]
    figure = go.Figure(
        go.Bar(
            x=plot_df["percentage"],
            y=plot_df["rule_name"],
            orientation="h",
            marker={"color": colors, "line": {"width": 0}},
            text=[f"{value:.1f}%" for value in plot_df["percentage"]],
            textposition="outside",
            textfont={"color": "#334155", "size": 12},
            cliponaxis=False,
            hovertemplate="%{y}<br>通过率：%{x:.1f}%<extra></extra>",
        )
    )
    figure.update_layout(
        height=max(260, 48 * len(plot_df) + 70),
        margin={"l": 8, "r": 46, "t": 6, "b": 8},
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        font={
            "family": "Microsoft YaHei, PingFang SC, Noto Sans SC, sans-serif",
            "size": 13,
            "color": "#334155",
        },
        xaxis={
            "range": [0, 108],
            "ticksuffix": "%",
            "gridcolor": "#EEF2F7",
            "zeroline": False,
            "tickfont": {"size": 11, "color": "#94A3B8"},
            "fixedrange": True,
        },
        yaxis={"fixedrange": True},
        bargap=0.4,
    )
    return figure


def render_quality_banner(report: QualityReport, summary_df: pd.DataFrame) -> None:
    score = report.get_quality_score()
    level = report.get_quality_level()
    css_class = {"优秀": "excellent", "良好": "good", "一般": "warning"}.get(level, "danger")
    if report.total_invalid_records == 0:
        detail = (
            f"共校验 {report.total_rows} 行数据，全部 {len(report.results)} 条规则均通过，"
            "数据质量表现良好。"
        )
    else:
        worst = summary_df.sort_values(
            ["pass_rate", "invalid_count"], ascending=[True, False]
        ).iloc[0]
        worst_name = html.escape(str(worst["rule_name"]))
        worst_rate = float(worst["pass_rate"]) * 100
        detail = (
            f"共校验 {report.total_rows} 行数据，其中 {report.invalid_row_count} 行存在异常；"
            f"通过率最低的规则为「{worst_name}」（{worst_rate:.1f}%），建议优先排查。"
        )
    banner = f"""
    <div class="quality-banner {css_class}">
      <div class="quality-banner-score">{score:.2f}<span>分</span></div>
      <div class="quality-banner-body">
        <div class="quality-banner-title">整体数据质量：{html.escape(level)}</div>
        <div class="quality-banner-desc">{detail}</div>
      </div>
    </div>
    """
    st.markdown(banner, unsafe_allow_html=True)


def render_report(report: QualityReport) -> None:
    summary_df = report.to_dataframe()

    st.subheader("校验概览")
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("总数据量", report.total_rows)
    col2.metric(
        "异常数据量",
        report.invalid_row_count,
        help="至少命中一条规则的数据行数（按原始行号去重）",
    )
    col3.metric(
        "异常记录数",
        report.total_invalid_records,
        help="规则 × 行的异常记录总数，同一行命中多条规则会重复计数",
    )
    col4.metric("质量评分", f"{report.get_quality_score():.2f}")
    col5.metric("质量等级", report.get_quality_level())
    render_quality_banner(report, summary_df)

    with st.container(border=True):
        st.subheader("各规则通过率")
        st.plotly_chart(
            build_pass_rate_chart(summary_df),
            width="stretch",
            config={"displayModeBar": False},
        )

    st.subheader("规则校验汇总")
    display_summary = pd.DataFrame(
        {
            "规则名称": summary_df["rule_name"],
            "规则类型": summary_df["rule_type"].map(
                lambda value: RULE_TYPE_LABELS.get(value, value)
            ),
            "字段": summary_df["column"],
            "总行数": summary_df["total_rows"],
            "异常行数": summary_df["invalid_count"],
            "通过率(%)": (summary_df["pass_rate"] * 100).round(1),
            "严重级别": summary_df["severity"].map(lambda value: SEVERITY_LABELS.get(value, value)),
            "权重": summary_df["weight"],
            "提示信息": summary_df["message"],
        }
    )
    st.dataframe(
        display_summary,
        hide_index=True,
        column_config={
            "总行数": st.column_config.NumberColumn("总行数", width="small"),
            "异常行数": st.column_config.NumberColumn("异常行数", width="small"),
            "通过率(%)": st.column_config.ProgressColumn(
                "通过率", format="%.1f%%", min_value=0.0, max_value=100.0
            ),
        },
    )

    st.subheader("异常数据明细")
    invalid_df = report.get_all_invalid_rows()
    filtered_invalid_df = invalid_df
    if invalid_df.empty:
        st.success("未发现异常数据，所有已启用规则均已通过校验。")
    else:
        rule_options = sorted(invalid_df["rule_name"].unique().tolist())
        selected_rules = st.multiselect(
            "按规则筛选", rule_options, default=rule_options, key="invalid_rule_filter"
        )
        filtered_invalid_df = invalid_df[invalid_df["rule_name"].isin(selected_rules)]
        involved_rows = (
            filtered_invalid_df["row_index"].nunique() if not filtered_invalid_df.empty else 0
        )
        st.caption(f"共 {len(filtered_invalid_df)} 条异常记录，涉及 {involved_rows} 行原始数据")
        display_invalid = filtered_invalid_df.rename(
            columns={
                "rule_name": "规则名称",
                "rule_type": "规则类型",
                "row_index": "原始行号",
            }
        )
        display_invalid["规则类型"] = display_invalid["规则类型"].map(
            lambda value: RULE_TYPE_LABELS.get(value, value)
        )
        st.dataframe(display_invalid, hide_index=True)

    with st.container(border=True):
        st.subheader("报告导出")
        export_col1, export_col2 = st.columns([1.25, 1])
        export_col1.download_button(
            "下载校验报告 Excel（规则汇总 + 异常明细）",
            data=build_excel_bytes(display_summary, invalid_df),
            file_name="数据质量校验报告.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_report_excel",
            type="primary",
            width="stretch",
        )
        if invalid_df.empty:
            export_col2.caption("当前没有异常数据，无需导出明细 CSV。")
        else:
            export_col2.download_button(
                "下载异常明细 CSV",
                data=filtered_invalid_df.to_csv(index=False).encode("utf-8-sig"),
                file_name="异常明细.csv",
                mime="text/csv",
                key="download_invalid_csv",
                width="stretch",
            )


def render_param_inputs(
    rule_type: str,
    key_prefix: str,
    current_params: Optional[dict] = None,
) -> tuple[dict, list[str]]:
    """按规则类型渲染参数输入控件，返回 (params, 错误信息列表)。"""
    current_params = current_params or {}
    params: dict = {}
    errors: list[str] = []
    if rule_type == "range":
        col_min, col_max = st.columns(2)
        min_value = current_params.get("min")
        max_value = current_params.get("max")
        min_text = col_min.text_input(
            "最小值（留空不限）",
            value="" if min_value is None else str(min_value),
            key=f"{key_prefix}_min",
        )
        max_text = col_max.text_input(
            "最大值（留空不限）",
            value="" if max_value is None else str(max_value),
            key=f"{key_prefix}_max",
        )
        try:
            parsed_min = parse_number_input(min_text, "最小值")
            parsed_max = parse_number_input(max_text, "最大值")
        except ValueError as exc:
            errors.append(str(exc))
        else:
            if parsed_min is not None:
                params["min"] = parsed_min
            if parsed_max is not None:
                params["max"] = parsed_max
    elif rule_type == "regex":
        pattern = current_params.get("pattern", "")
        params["pattern"] = st.text_input(
            "正则表达式",
            value=str(pattern),
            key=f"{key_prefix}_pattern",
        )
    elif rule_type == "enum":
        values = current_params.get("values") or []
        values_text = st.text_input(
            "允许值（用英文逗号分隔）",
            value=", ".join(str(value) for value in values),
            key=f"{key_prefix}_values",
        )
        params["values"] = [
            item.strip() for item in values_text.replace("，", ",").split(",") if item.strip()
        ]
    elif rule_type == "date":
        date_format = current_params.get("format", "%Y-%m-%d")
        params["format"] = st.text_input(
            "日期格式（Python strftime 格式）",
            value=str(date_format),
            key=f"{key_prefix}_format",
        )
    elif rule_type == "cross_field":
        col_left, col_right = st.columns(2)
        params["left"] = col_left.text_input(
            "左字段",
            value=str(current_params.get("left", "")),
            key=f"{key_prefix}_left",
        )
        params["right"] = col_right.text_input(
            "右字段",
            value=str(current_params.get("right", "")),
            key=f"{key_prefix}_right",
        )
        col_operator, col_type = st.columns(2)
        operators = ["<=", "<", ">=", ">", "==", "!="]
        current_operator = current_params.get("operator", "<=")
        operator_index = operators.index(current_operator) if current_operator in operators else 0
        params["operator"] = col_operator.selectbox(
            "比较运算",
            operators,
            index=operator_index,
            key=f"{key_prefix}_operator",
        )
        value_types = ["number", "date"]
        current_value_type = current_params.get("value_type", "number")
        value_type_index = (
            value_types.index(current_value_type) if current_value_type in value_types else 0
        )
        params["value_type"] = col_type.selectbox(
            "值类型",
            value_types,
            index=value_type_index,
            key=f"{key_prefix}_value_type",
        )
        if params["value_type"] == "date":
            date_format = current_params.get("format", "%Y-%m-%d")
            params["format"] = st.text_input(
                "日期格式（Python strftime 格式）",
                value=str(date_format),
                key=f"{key_prefix}_format",
            )
    else:
        st.caption("该规则类型无需额外参数。")
    return params, errors


def format_display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(BASE_DIR.resolve()))
    except ValueError:
        return str(path)


def render_rule_management(store: RuleStore) -> None:
    st.subheader("规则管理")
    st.caption(f"规则库文件：{format_display_path(store.path)}")

    flash_message = st.session_state.pop("rule_flash", None)
    if flash_message:
        st.success(flash_message)

    rules = store.list_rules()
    enabled_count = sum(1 for rule in rules if rule.get("enabled", True))
    if rules:
        rows = [
            {
                "规则名称": rule["rule_name"],
                "规则类型": RULE_TYPE_LABELS.get(rule["rule_type"], rule["rule_type"]),
                "字段": rule.get("column") or "-",
                "参数": (
                    json.dumps(rule.get("params", {}), ensure_ascii=False)
                    if rule.get("params")
                    else "-"
                ),
                "严重级别": SEVERITY_LABELS.get(rule.get("severity", "medium"), "中"),
                "权重": rule.get("weight", 1.0),
                "启用": "是" if rule.get("enabled", True) else "否",
                "说明": rule.get("description", ""),
            }
            for rule in rules
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption(f"规则库共 {len(rules)} 条规则，当前启用 {enabled_count} 条。")
    else:
        st.info("当前规则库为空，请在下方新增规则。")

    add_col, manage_col = st.columns([1, 1], gap="large")

    with add_col:
        with st.container(border=True):
            st.markdown("##### 新增规则")
            st.caption(
                "内置规则类型：not_null 非空、unique 唯一、range 范围、regex 正则、"
                "enum 枚举、date 日期、cross_field 跨字段"
            )
            rule_type = st.selectbox("规则类型", UI_RULE_TYPES, key="new_rule_type")
            col_left, col_right = st.columns(2)
            rule_name = col_left.text_input("规则名称", key="new_rule_name")
            column = col_right.text_input("校验字段", key="new_rule_column")
            params, param_errors = render_param_inputs(rule_type, "new_rule")
            severity_col, weight_col = st.columns(2)
            severity = severity_col.selectbox(
                "严重级别",
                SEVERITY_LEVELS,
                index=1,
                format_func=lambda value: f"{SEVERITY_LABELS.get(value, value)}（{value}）",
                key="new_rule_severity",
            )
            weight = weight_col.number_input(
                "规则权重",
                min_value=0.1,
                max_value=100.0,
                value=1.0,
                step=0.1,
                key="new_rule_weight",
            )
            description = st.text_input("规则说明（可选）", key="new_rule_desc")

            if st.button("添加规则", key="btn_add_rule", type="primary", width="stretch"):
                if param_errors:
                    st.error("；".join(param_errors))
                else:
                    try:
                        store.add_rule(
                            rule_name=rule_name,
                            rule_type=rule_type,
                            column=column or None,
                            params=params,
                            description=description,
                            severity=severity,
                            weight=weight,
                        )
                        st.session_state["_pending_rule_select"] = rule_name.strip()
                        st.session_state["rule_flash"] = f"规则「{rule_name.strip()}」已添加"
                        st.rerun()
                    except Exception as exc:
                        st.error(f"添加失败：{exc}")

    with manage_col:
        with st.container(border=True):
            st.markdown("##### 管理已有规则")
            if not rules:
                st.caption("暂无可管理的规则，请先在左侧新增。")
                return

            rule_names = [rule["rule_name"] for rule in rules]
            pending_name = st.session_state.pop("_pending_rule_select", None)
            if pending_name in rule_names:
                st.session_state["manage_rule_name"] = pending_name
            selected_name = st.selectbox("选择规则", rule_names, key="manage_rule_name")
            current_rule = next(rule for rule in rules if rule["rule_name"] == selected_name)
            status_text = "已启用" if current_rule.get("enabled", True) else "已停用"
            type_label = RULE_TYPE_LABELS.get(current_rule["rule_type"], current_rule["rule_type"])
            st.caption(f"当前状态：{status_text} ｜ 规则类型：{type_label}")

            action_col1, action_col2 = st.columns(2)
            toggle_label = "停用规则" if current_rule.get("enabled", True) else "启用规则"
            if action_col1.button(toggle_label, key="btn_toggle_rule", width="stretch"):
                new_enabled = not current_rule.get("enabled", True)
                store.update_rule(selected_name, enabled=new_enabled)
                st.session_state["rule_flash"] = (
                    f"规则「{selected_name}」已{'启用' if new_enabled else '停用'}"
                )
                st.session_state["_pending_rule_select"] = selected_name
                st.rerun()
            if action_col2.button("删除规则", key="btn_delete_rule", width="stretch"):
                store.delete_rule(selected_name)
                remaining_names = [rule["rule_name"] for rule in store.list_rules()]
                if remaining_names:
                    st.session_state["_pending_rule_select"] = remaining_names[0]
                st.session_state["rule_flash"] = f"规则「{selected_name}」已删除"
                st.rerun()

            with st.expander("编辑规则"):
                edit_name = st.text_input(
                    "规则名称",
                    value=current_rule["rule_name"],
                    key=f"edit_name_{selected_name}",
                )
                current_type_index = (
                    UI_RULE_TYPES.index(current_rule["rule_type"])
                    if current_rule["rule_type"] in UI_RULE_TYPES
                    else 0
                )
                edit_type = st.selectbox(
                    "规则类型",
                    UI_RULE_TYPES,
                    index=current_type_index,
                    key=f"edit_type_{selected_name}",
                )
                edit_column = st.text_input(
                    "校验字段",
                    value=current_rule.get("column") or "",
                    key=f"edit_column_{selected_name}",
                )
                edit_params, edit_errors = render_param_inputs(
                    edit_type,
                    f"edit_{selected_name}",
                    current_rule.get("params", {}),
                )
                edit_severity_col, edit_weight_col = st.columns(2)
                current_severity = current_rule.get("severity", "medium")
                severity_index = (
                    SEVERITY_LEVELS.index(current_severity)
                    if current_severity in SEVERITY_LEVELS
                    else 1
                )
                edit_severity = edit_severity_col.selectbox(
                    "严重级别",
                    SEVERITY_LEVELS,
                    index=severity_index,
                    format_func=lambda value: f"{SEVERITY_LABELS.get(value, value)}（{value}）",
                    key=f"edit_severity_{selected_name}",
                )
                edit_weight = edit_weight_col.number_input(
                    "规则权重",
                    min_value=0.1,
                    max_value=100.0,
                    value=float(current_rule.get("weight", 1.0)),
                    step=0.1,
                    key=f"edit_weight_{selected_name}",
                )
                edit_description = st.text_input(
                    "规则说明",
                    value=current_rule.get("description", ""),
                    key=f"edit_desc_{selected_name}",
                )
                if st.button(
                    "保存修改",
                    key=f"btn_save_rule_{selected_name}",
                    type="primary",
                    width="stretch",
                ):
                    if edit_errors:
                        st.error("；".join(edit_errors))
                    else:
                        try:
                            store.update_rule(
                                selected_name,
                                new_rule_name=edit_name,
                                rule_type=edit_type,
                                column=edit_column or None,
                                params=edit_params,
                                description=edit_description,
                                severity=edit_severity,
                                weight=edit_weight,
                            )
                            st.session_state["_pending_rule_select"] = edit_name.strip()
                            st.session_state["rule_flash"] = f"规则「{edit_name.strip()}」已更新"
                            st.rerun()
                        except Exception as exc:
                            st.error(f"保存失败：{exc}")


def render_sidebar(store: RuleStore) -> None:
    rules = store.list_rules()
    enabled_count = sum(1 for rule in rules if rule.get("enabled", True))
    with st.sidebar:
        st.markdown("### 引擎概览")
        st.markdown(
            f"""
            <div class="side-card">
              <div class="side-row"><span>校验规则</span><strong>{len(rules)} 条</strong></div>
              <div class="side-row"><span>启用中</span><strong>{enabled_count} 条</strong></div>
              <div class="side-row"><span>规则类型</span><strong>{len(SUPPORTED_RULE_TYPES)} 类</strong></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("### 质量评分标准")
        st.markdown(
            """
            <div class="side-card">
              <div class="side-row">
                <span class="grade-dot" style="background:#10B981"></span>
                <span style="flex:1">优秀</span><strong>≥ 95</strong>
              </div>
              <div class="side-row">
                <span class="grade-dot" style="background:#3B82F6"></span>
                <span style="flex:1">良好</span><strong>≥ 85</strong>
              </div>
              <div class="side-row">
                <span class="grade-dot" style="background:#F59E0B"></span>
                <span style="flex:1">一般</span><strong>≥ 70</strong>
              </div>
              <div class="side-row">
                <span class="grade-dot" style="background:#EF4444"></span>
                <span style="flex:1">较差</span><strong>&lt; 70</strong>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("### 使用指引")
        st.markdown(
            "1. 选择示例数据或上传 CSV / Excel 文件\n"
            "2. 查看质量评分、规则通过率与异常明细\n"
            "3. 在「规则管理」新增、编辑或启停规则\n"
            "4. 导出 CSV / Excel 报告留存分析"
        )
        st.caption(f"规则库：{store.path.name}")


def main() -> None:
    st.set_page_config(
        page_title="数据质量校验规则引擎",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)
    st.title("数据质量校验规则引擎")
    st.caption("规则配置化 · 多类型校验 · 批量执行 · 质量报告输出")
    st.markdown(
        '<div class="hero-badges">'
        '<span class="hero-badge">8 类校验规则</span>'
        '<span class="hero-badge">加权质量评分与等级</span>'
        '<span class="hero-badge">CSV / Excel 报告导出</span>'
        '<span class="hero-badge">批量与数据库校验</span>'
        "</div>",
        unsafe_allow_html=True,
    )

    store = RuleStore(DEFAULT_RULES_PATH)
    render_sidebar(store)
    tab_validate, tab_rules = st.tabs(["数据校验", "规则管理"])

    with tab_validate:
        with st.container(border=True):
            st.subheader("数据源")
            data_source = st.radio(
                "选择数据来源", ["示例数据", "上传文件"], horizontal=True, key="data_source"
            )
            df: Optional[pd.DataFrame] = None
            if data_source == "示例数据":
                if SAMPLE_DATA_PATH.is_file():
                    df = pd.read_csv(SAMPLE_DATA_PATH, encoding="utf-8-sig")
                    st.caption(f"已加载示例数据 {SAMPLE_DATA_PATH.name}，共 {len(df)} 行")
                else:
                    st.error(f"示例数据文件不存在：{SAMPLE_DATA_PATH}")
            else:
                uploaded_file = st.file_uploader(
                    "上传 CSV / Excel 文件", type=["csv", "xlsx"], key="data_upload"
                )
                if uploaded_file is not None:
                    try:
                        sheet_name: Union[str, int] = 0
                        if Path(uploaded_file.name).suffix.lower() in (".xlsx", ".xls"):
                            sheet_names = list_excel_sheet_names(uploaded_file.getvalue())
                            if sheet_names:
                                sheet_name = st.selectbox(
                                    "选择工作表", sheet_names, key="upload_sheet_name"
                                )
                        df = read_uploaded_file(uploaded_file, sheet_name=sheet_name)
                        st.caption(f"已加载文件 {uploaded_file.name}，共 {len(df)} 行")
                    except Exception as exc:
                        st.error(f"文件读取失败：{exc}")

        if df is None:
            if data_source == "上传文件":
                st.info("请上传 CSV 或 Excel 文件后查看校验结果。")
        else:
            rules_config = store.to_config()
            if not any(rule.get("enabled", True) for rule in rules_config["rules"]):
                st.warning("当前没有已启用的校验规则，请先在「规则管理」中添加或启用规则。")
            else:
                try:
                    report = run_engine_by_config(df, rules_config)
                except Exception as exc:
                    st.error(f"校验执行失败：{exc}")
                else:
                    render_report(report)

    with tab_rules:
        render_rule_management(store)


if __name__ == "__main__":
    main()
