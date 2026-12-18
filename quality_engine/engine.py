"""数据质量校验规则引擎主体。"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Union

import pandas as pd

from .report import QualityReport, RuleResult
from .rules import RULE_CHECKERS, Rule, build_message, get_referenced_columns


class DataQualityRuleEngine:
    """数据质量校验规则引擎。

    负责注册规则、逐条执行规则并汇总为 QualityReport。
    支持 not_null / unique / range / regex / enum / custom 六类规则。
    """

    def __init__(self, df: pd.DataFrame):
        if not isinstance(df, pd.DataFrame):
            raise TypeError("df 必须是 pandas.DataFrame")
        self.df = df
        self.rules: List[Rule] = []
        self.report = QualityReport()

    def add_rule(
        self,
        rule_name: str,
        rule_type: str,
        column: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
        description: str = "",
        severity: str = "medium",
        weight: float = 1.0,
    ) -> "DataQualityRuleEngine":
        """添加校验规则，非法配置在添加阶段即抛出 ValueError。"""
        rule = Rule(
            rule_name=rule_name,
            rule_type=rule_type,
            column=column,
            params={} if params is None else params,
            enabled=enabled,
            description=description,
            severity=severity,
            weight=weight,
        )
        self._append_rule(rule)
        return self

    def add_rules(self, rules: Iterable[Union[Rule, Dict[str, Any]]]) -> "DataQualityRuleEngine":
        """批量添加规则，支持 Rule 对象或字典配置。"""
        for item in rules:
            rule = item if isinstance(item, Rule) else Rule.from_dict(item)
            self._append_rule(rule)
        return self

    def _append_rule(self, rule: Rule) -> None:
        self._validate_rule_against_df(rule)
        if any(existing.rule_name == rule.rule_name for existing in self.rules):
            raise ValueError(f"规则名称已存在: {rule.rule_name}")
        self.rules.append(rule)

    def _validate_rule_against_df(self, rule: Rule) -> None:
        for column in get_referenced_columns(rule):
            if column not in self.df.columns:
                raise ValueError(f"规则「{rule.rule_name}」引用的字段不存在: {column}")

    def execute(self) -> QualityReport:
        """执行所有已启用规则并返回质量报告。"""
        self.report = QualityReport()
        for rule in self.rules:
            if not rule.enabled:
                continue
            checker = RULE_CHECKERS.get(rule.rule_type)
            if checker is None:
                raise ValueError(f"不支持的校验规则类型: {rule.rule_type}")
            try:
                invalid_mask = checker(self.df, rule)
            except (TypeError, ValueError) as exc:
                raise type(exc)(f"规则「{rule.rule_name}」执行失败: {exc}") from exc
            except KeyError as exc:
                raise ValueError(
                    f"规则「{rule.rule_name}」引用的字段不存在: {rule.column}"
                ) from exc
            result = self._build_result(rule, invalid_mask, build_message(rule))
            self.report.add_result(result)
        return self.report

    def _build_result(
        self,
        rule: Rule,
        invalid_mask: pd.Series,
        message: str,
    ) -> RuleResult:
        if not isinstance(invalid_mask, pd.Series):
            raise TypeError(f"规则「{rule.rule_name}」的校验结果必须是 pandas.Series")
        if len(invalid_mask) != len(self.df):
            raise ValueError(f"规则「{rule.rule_name}」的校验结果长度与数据行数不一致")
        if not invalid_mask.index.equals(self.df.index):
            invalid_mask = pd.Series(invalid_mask.to_numpy(), index=self.df.index)
        if invalid_mask.isna().any():
            invalid_mask = invalid_mask.fillna(False)
        try:
            invalid_mask = invalid_mask.astype(bool)
        except (TypeError, ValueError) as exc:
            raise TypeError(f"规则「{rule.rule_name}」的校验结果必须是布尔类型") from exc

        invalid_rows = self.df[invalid_mask].copy()
        return RuleResult(
            rule_name=rule.rule_name,
            rule_type=rule.rule_type,
            column=rule.column,
            total_rows=len(self.df),
            invalid_count=int(invalid_mask.sum()),
            invalid_rows=invalid_rows,
            message=message,
            severity=rule.severity,
            weight=rule.weight,
        )
