"""校验规则定义、参数校验与各类规则的异常判定函数。

对应设计文档中的 Rule 模块：负责定义单条校验规则（非空、唯一、范围、正则、
枚举、自定义），并在规则构造阶段完成参数合法性检查。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from numbers import Real
from typing import Any, Callable, Dict, Optional

import pandas as pd

SUPPORTED_RULE_TYPES = ("not_null", "unique", "range", "regex", "enum", "custom")

# 内置规则默认提示信息，{column} 会在使用时替换为字段名
_BUILTIN_MESSAGES = {
    "not_null": "字段 {column} 存在空值",
    "unique": "字段 {column} 存在重复值",
    "range": "字段 {column} 存在超出范围的数据",
    "regex": "字段 {column} 存在不符合正则格式的数据",
    "enum": "字段 {column} 存在不在允许范围内的数据",
}


def _to_native_number(value: Any) -> Any:
    """将 numpy 等数值类型转换为原生 int/float，便于 JSON 序列化。"""
    number = float(value)
    return int(number) if number.is_integer() else number


def validate_rule_config(
    rule_name: Any,
    rule_type: Any,
    column: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
    enabled: bool = True,
    description: str = "",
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

    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError(f"规则「{rule_name}」的 params 必须是字典")
    params = dict(params)

    if column is not None and not isinstance(column, str):
        raise ValueError(f"规则「{rule_name}」的 column 必须是字符串或 None")
    if isinstance(column, str):
        column = column.strip()
    if rule_type != "custom":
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

    def __post_init__(self) -> None:
        validated = validate_rule_config(
            rule_name=self.rule_name,
            rule_type=self.rule_type,
            column=self.column,
            params=self.params,
            enabled=self.enabled,
            description=self.description,
        )
        self.rule_name = validated["rule_name"]
        self.rule_type = validated["rule_type"]
        self.column = validated["column"]
        self.params = validated["params"]
        self.enabled = validated["enabled"]
        self.description = validated["description"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_name": self.rule_name,
            "rule_type": self.rule_type,
            "column": self.column,
            "params": dict(self.params),
            "enabled": self.enabled,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Rule":
        if not isinstance(data, dict):
            raise ValueError("规则配置必须是字典")
        return cls(
            rule_name=data.get("rule_name"),
            rule_type=data.get("rule_type"),
            column=data.get("column"),
            params=data.get("params"),
            enabled=data.get("enabled", True),
            description=data.get("description", ""),
        )


def rule_to_json_dict(rule: Rule) -> Dict[str, Any]:
    """转换为可写入 JSON 的字典；含函数参数（custom 规则）时显式报错。"""
    for key, value in rule.params.items():
        if callable(value):
            raise ValueError(
                f"规则「{rule.rule_name}」的 params[{key}] 是函数，无法写入 JSON 配置"
            )
    return rule.to_dict()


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


def check_custom(df: pd.DataFrame, rule: Rule) -> pd.Series:
    func: Callable[[pd.DataFrame], pd.Series] = rule.params.get("func")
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
    "custom": check_custom,
}


def build_message(rule: Rule) -> str:
    """生成规则异常提示信息。"""
    if rule.rule_type == "custom":
        return str(rule.params.get("message", "自定义规则检测异常"))
    return _BUILTIN_MESSAGES[rule.rule_type].format(column=rule.column)
