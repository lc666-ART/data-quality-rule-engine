"""校验规则定义、参数校验与各类规则的异常判定函数。

对应设计文档中的 Rule 模块：负责定义单条校验规则（非空、唯一、范围、正则、
枚举、日期、跨字段、自定义），并在规则构造阶段完成参数合法性检查。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from numbers import Real
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

SUPPORTED_RULE_TYPES = (
    "not_null",
    "unique",
    "range",
    "regex",
    "enum",
    "date",
    "cross_field",
    "custom",
)

SEVERITY_LEVELS = ("low", "medium", "high", "critical")
SEVERITY_LABELS = {"low": "低", "medium": "中", "high": "高", "critical": "严重"}

CROSS_FIELD_OPERATORS = ("<", "<=", ">", ">=", "==", "!=")

DEFAULT_DATE_FORMAT = "%Y-%m-%d"

# Python 官方文档列出的全部 strftime/strptime 格式指令
_DATE_FORMAT_DIRECTIVES = frozenset("aAwdbBmyYHIpMSfzZjUWcxXGSuV%")

# 内置规则默认提示信息，{column} 会在使用时替换为字段名
_BUILTIN_MESSAGES = {
    "not_null": "字段 {column} 存在空值",
    "unique": "字段 {column} 存在重复值",
    "range": "字段 {column} 存在超出范围的数据",
    "regex": "字段 {column} 存在不符合正则格式的数据",
    "enum": "字段 {column} 存在不在允许范围内的数据",
    "date": "字段 {column} 存在日期格式不合法的数据",
}


def _to_native_number(value: Any) -> Any:
    """将 numpy 等数值类型转换为原生 int/float，便于 JSON 序列化。"""
    number = float(value)
    return int(number) if number.is_integer() else number


def _validate_date_format(rule_name: str, date_format: Any) -> str:
    if not isinstance(date_format, str) or not date_format.strip():
        raise ValueError(f"规则「{rule_name}」的日期格式 format 必须是非空字符串")
    # 先显式校验 % 指令，避免不同平台 strftime/strptime 对非法格式的处理差异
    index = 0
    while index < len(date_format):
        if date_format[index] == "%":
            if index + 1 >= len(date_format):
                raise ValueError(f"规则「{rule_name}」的日期格式无效: {date_format}")
            directive = date_format[index + 1]
            if directive not in _DATE_FORMAT_DIRECTIVES:
                raise ValueError(f"规则「{rule_name}」的日期格式无效: {date_format}")
            index += 2
        else:
            index += 1
    try:
        sample = datetime(2000, 1, 2).strftime(date_format)
        datetime.strptime(sample, date_format)
    except ValueError as exc:
        raise ValueError(f"规则「{rule_name}」的日期格式无效: {date_format}") from exc
    return date_format


def validate_rule_config(
    rule_name: Any,
    rule_type: Any,
    column: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
    enabled: bool = True,
    description: str = "",
    severity: str = "medium",
    weight: float = 1.0,
) -> Dict[str, Any]:
    """校验并标准化单条规则配置。

    校验失败时抛出 ValueError，并给出明确的中文错误信息。
    """
    if not isinstance(rule_name, str) or not rule_name.strip():
        raise ValueError("rule_name 必须是非空字符串")
    rule_name = rule_name.strip()

    if rule_type not in SUPPORTED_RULE_TYPES:
        raise ValueError(
            f"不支持的校验规则类型: {rule_type}，支持: {', '.join(SUPPORTED_RULE_TYPES)}"
        )

    if not isinstance(severity, str) or severity.strip().lower() not in SEVERITY_LEVELS:
        raise ValueError(f"规则「{rule_name}」的 severity 必须是: {', '.join(SEVERITY_LEVELS)}")
    severity = severity.strip().lower()

    if isinstance(weight, bool) or not isinstance(weight, Real):
        raise ValueError(f"规则「{rule_name}」的 weight 必须是大于 0 的数字")
    weight_value = float(weight)
    if not math.isfinite(weight_value) or weight_value <= 0:
        raise ValueError(f"规则「{rule_name}」的 weight 必须是大于 0 的数字")

    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError(f"规则「{rule_name}」的 params 必须是字典")
    params = dict(params)

    if column is not None and not isinstance(column, str):
        raise ValueError(f"规则「{rule_name}」的 column 必须是字符串或 None")
    if isinstance(column, str):
        column = column.strip()
    if rule_type not in ("custom", "cross_field"):
        if not column:
            raise ValueError(f"规则「{rule_name}」必须指定校验字段 column")
    elif column == "":
        column = None

    if rule_type == "range":
        min_value = params.get("min")
        max_value = params.get("max")
        if min_value is None and max_value is None:
            raise ValueError(f"规则「{rule_name}」的 range 规则至少需要提供 min 或 max 参数")
        for label, value in (("min", min_value), ("max", max_value)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, Real)):
                raise ValueError(f"规则「{rule_name}」的 {label} 必须是数字")
        if min_value is not None and max_value is not None and min_value > max_value:
            raise ValueError(f"规则「{rule_name}」的 min 不能大于 max")
        if min_value is not None:
            params["min"] = _to_native_number(min_value)
        if max_value is not None:
            params["max"] = _to_native_number(max_value)

    elif rule_type == "regex":
        pattern = params.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise ValueError(f"规则「{rule_name}」的 regex 规则必须提供 pattern 参数")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"规则「{rule_name}」的正则表达式无效: {exc}") from exc

    elif rule_type == "enum":
        values = params.get("values")
        if not isinstance(values, (list, tuple, set)) or len(values) == 0:
            raise ValueError(f"规则「{rule_name}」的 enum 规则必须提供非空的 values 列表")
        params["values"] = list(values)

    elif rule_type == "date":
        params["format"] = _validate_date_format(
            rule_name, params.get("format", DEFAULT_DATE_FORMAT)
        )

    elif rule_type == "cross_field":
        left = params.get("left")
        right = params.get("right")
        if not isinstance(left, str) or not left.strip():
            raise ValueError(f"规则「{rule_name}」的 cross_field 规则必须提供 left 字段")
        if not isinstance(right, str) or not right.strip():
            raise ValueError(f"规则「{rule_name}」的 cross_field 规则必须提供 right 字段")
        params["left"] = left.strip()
        params["right"] = right.strip()
        if params.get("operator") not in CROSS_FIELD_OPERATORS:
            raise ValueError(
                f"规则「{rule_name}」的 cross_field 规则 operator 必须为: "
                f"{', '.join(CROSS_FIELD_OPERATORS)}"
            )
        value_type = params.get("value_type", "number")
        if value_type not in ("number", "date"):
            raise ValueError(
                f"规则「{rule_name}」的 cross_field 规则 value_type 必须为 number 或 date"
            )
        params["value_type"] = value_type
        if value_type == "date":
            params["format"] = _validate_date_format(
                rule_name, params.get("format", DEFAULT_DATE_FORMAT)
            )

    elif rule_type == "custom":
        if not callable(params.get("func")):
            raise ValueError(f"规则「{rule_name}」的 custom 规则必须提供可调用的 func 参数")

    return {
        "rule_name": rule_name,
        "rule_type": rule_type,
        "column": column,
        "params": params,
        "enabled": bool(enabled),
        "description": "" if description is None else str(description),
        "severity": severity,
        "weight": weight_value,
    }


@dataclass
class Rule:
    """单条校验规则定义。"""

    rule_name: str
    rule_type: str
    column: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    description: str = ""
    severity: str = "medium"
    weight: float = 1.0

    def __post_init__(self) -> None:
        validated = validate_rule_config(
            rule_name=self.rule_name,
            rule_type=self.rule_type,
            column=self.column,
            params=self.params,
            enabled=self.enabled,
            description=self.description,
            severity=self.severity,
            weight=self.weight,
        )
        self.rule_name = validated["rule_name"]
        self.rule_type = validated["rule_type"]
        self.column = validated["column"]
        self.params = validated["params"]
        self.enabled = validated["enabled"]
        self.description = validated["description"]
        self.severity = validated["severity"]
        self.weight = validated["weight"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_name": self.rule_name,
            "rule_type": self.rule_type,
            "column": self.column,
            "params": dict(self.params),
            "enabled": self.enabled,
            "description": self.description,
            "severity": self.severity,
            "weight": self.weight,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Rule":
        if not isinstance(data, dict):
            raise ValueError("规则配置必须是字典")
        rule_name = data.get("rule_name")
        if not isinstance(rule_name, str) or not rule_name.strip():
            raise ValueError("rule_name 必须是非空字符串")
        rule_type = data.get("rule_type")
        if not isinstance(rule_type, str):
            raise ValueError(f"不支持的校验规则类型: {rule_type}")
        column = data.get("column")
        if column is not None and not isinstance(column, str):
            raise ValueError(f"规则「{rule_name}」的 column 必须是字符串或 None")
        params = data.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise ValueError(f"规则「{rule_name}」的 params 必须是字典")
        description = data.get("description", "")
        severity = data.get("severity", "medium")
        if not isinstance(severity, str):
            raise ValueError(f"规则「{rule_name}」的 severity 必须是字符串")
        weight = data.get("weight", 1.0)
        if isinstance(weight, bool) or not isinstance(weight, Real):
            raise ValueError(f"规则「{rule_name}」的 weight 必须是大于 0 的数字")
        return cls(
            rule_name=rule_name,
            rule_type=rule_type,
            column=column,
            params=params,
            enabled=bool(data.get("enabled", True)),
            description="" if description is None else str(description),
            severity=severity,
            weight=float(weight),
        )


def rule_to_json_dict(rule: Rule) -> Dict[str, Any]:
    """转换为可写入 JSON 的字典；含函数参数（custom 规则）时显式报错。"""
    for key, value in rule.params.items():
        if callable(value):
            raise ValueError(f"规则「{rule.rule_name}」的 params[{key}] 是函数，无法写入 JSON 配置")
    return rule.to_dict()


def get_referenced_columns(rule: Rule) -> List[str]:
    """返回规则引用到的所有数据列（跨字段规则包含左右两个字段）。"""
    columns: List[str] = []
    if rule.column:
        columns.append(rule.column)
    if rule.rule_type == "cross_field":
        for key in ("left", "right"):
            referenced = rule.params.get(key)
            if referenced and referenced not in columns:
                columns.append(referenced)
    return columns


def check_not_null(df: pd.DataFrame, rule: Rule) -> pd.Series:
    return df[rule.column].isnull()


def check_unique(df: pd.DataFrame, rule: Rule) -> pd.Series:
    # 空值不参与重复判定，是否允许空值由 not_null 规则单独约束
    return df[rule.column].duplicated(keep=False) & df[rule.column].notnull()


def check_range(df: pd.DataFrame, rule: Rule) -> pd.Series:
    min_value = rule.params.get("min")
    max_value = rule.params.get("max")
    series = pd.to_numeric(df[rule.column], errors="coerce")
    # 无法转换为数值（含空值）以及超出上下界的数据都视为异常
    invalid_mask = series.isnull()
    if min_value is not None:
        invalid_mask = invalid_mask | (series.notna() & (series < min_value))
    if max_value is not None:
        invalid_mask = invalid_mask | (series.notna() & (series > max_value))
    return invalid_mask.fillna(False).astype(bool)


def check_regex(df: pd.DataFrame, rule: Rule) -> pd.Series:
    pattern = rule.params.get("pattern")
    series = df[rule.column]
    matched = series.astype(str).str.match(pattern, na=False)
    return (~matched & series.notnull()).fillna(False).astype(bool)


def check_enum(df: pd.DataFrame, rule: Rule) -> pd.Series:
    allowed_values = rule.params.get("values", [])
    series = df[rule.column]
    return (~series.isin(allowed_values) & series.notnull()).fillna(False).astype(bool)


def check_date(df: pd.DataFrame, rule: Rule) -> pd.Series:
    date_format = rule.params.get("format", DEFAULT_DATE_FORMAT)
    parsed = pd.to_datetime(df[rule.column], format=date_format, errors="coerce")
    return parsed.isna().fillna(False).astype(bool)


def check_cross_field(df: pd.DataFrame, rule: Rule) -> pd.Series:
    left_column = rule.params["left"]
    right_column = rule.params["right"]
    left_raw = df[left_column]
    right_raw = df[right_column]
    if rule.params.get("value_type", "number") == "date":
        date_format = rule.params.get("format", DEFAULT_DATE_FORMAT)
        left = pd.to_datetime(left_raw, format=date_format, errors="coerce")
        right = pd.to_datetime(right_raw, format=date_format, errors="coerce")
    else:
        left = pd.to_numeric(left_raw, errors="coerce")
        right = pd.to_numeric(right_raw, errors="coerce")

    # 非空但无法解析为数值/日期的值视为异常；空值交给 not_null 规则处理
    parse_invalid = (left.isna() & left_raw.notna()) | (right.isna() & right_raw.notna())
    both_valid = left.notna() & right.notna()

    operator = rule.params["operator"]
    if operator == "<":
        comparison = left < right
    elif operator == "<=":
        comparison = left <= right
    elif operator == ">":
        comparison = left > right
    elif operator == ">=":
        comparison = left >= right
    elif operator == "==":
        comparison = left == right
    else:
        comparison = left != right
    return (parse_invalid | (both_valid & ~comparison)).fillna(False).astype(bool)


def check_custom(df: pd.DataFrame, rule: Rule) -> pd.Series:
    func = rule.params.get("func")
    if not callable(func):
        raise ValueError("custom 规则必须提供 func 参数")
    invalid_mask = func(df)
    if not isinstance(invalid_mask, pd.Series):
        raise TypeError("custom 规则的 func 必须返回 pandas.Series")
    if len(invalid_mask) != len(df):
        raise ValueError("custom 规则的 func 返回结果长度必须与数据行数一致")
    if not invalid_mask.index.equals(df.index):
        invalid_mask = pd.Series(invalid_mask.to_numpy(), index=df.index)
    return invalid_mask.fillna(False).astype(bool)


RULE_CHECKERS: Dict[str, Callable[[pd.DataFrame, Rule], pd.Series]] = {
    "not_null": check_not_null,
    "unique": check_unique,
    "range": check_range,
    "regex": check_regex,
    "enum": check_enum,
    "date": check_date,
    "cross_field": check_cross_field,
    "custom": check_custom,
}


def build_message(rule: Rule) -> str:
    """生成规则异常提示信息。"""
    if rule.rule_type == "custom":
        return str(rule.params.get("message", "自定义规则检测异常"))
    if rule.params.get("message"):
        return str(rule.params["message"])
    if rule.rule_type == "cross_field":
        return (
            f"字段 {rule.params['left']} 与 {rule.params['right']} "
            f"不满足 {rule.params['operator']} 约束"
        )
    return _BUILTIN_MESSAGES[rule.rule_type].format(column=rule.column)
