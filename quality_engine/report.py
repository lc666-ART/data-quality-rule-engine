"""校验结果与质量报告：汇总、异常明细、质量评分与导出。

对应设计文档中的 DataQualityReport 模块。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Union

import pandas as pd

SUMMARY_COLUMNS = [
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

# 异常明细中附加的定位列，导出时放在原始数据列之前
INVALID_META_COLUMNS = ("rule_name", "rule_type", "row_index")

SUPPORTED_EXPORT_SUFFIXES = (".csv", ".xlsx")


@dataclass
class RuleResult:
    """单条规则校验结果。"""

    rule_name: str
    rule_type: str
    column: Optional[str]
    total_rows: int
    invalid_count: int
    invalid_rows: pd.DataFrame
    message: str
    severity: str = "medium"
    weight: float = 1.0

    @property
    def pass_rate(self) -> float:
        if self.total_rows == 0:
            return 0.0
        return round((self.total_rows - self.invalid_count) / self.total_rows, 4)

    @property
    def passed_count(self) -> int:
        return self.total_rows - self.invalid_count

    def to_dict(self) -> dict:
        return {
            "rule_name": self.rule_name,
            "rule_type": self.rule_type,
            "column": self.column,
            "total_rows": self.total_rows,
            "invalid_count": self.invalid_count,
            "pass_rate": self.pass_rate,
            "message": self.message,
            "severity": self.severity,
            "weight": self.weight,
        }


@dataclass
class QualityReport:
    """数据质量校验总报告。"""

    results: List[RuleResult] = field(default_factory=list)

    def add_result(self, result: RuleResult) -> None:
        self.results.append(result)

    def to_dataframe(self) -> pd.DataFrame:
        """规则汇总表；无结果时也保留完整表头，避免下游取列报错。"""
        rows = [r.to_dict() for r in self.results]
        return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)

    def get_all_invalid_rows(self) -> pd.DataFrame:
        """汇总所有异常数据，附加规则名称、规则类型与原始行号。

        原数据若本身包含 rule_name / rule_type / row_index 同名列，会以
        校验元信息覆盖，避免 DataFrame.insert 因列名冲突报错。
        """
        invalid_list: List[pd.DataFrame] = []
        for result in self.results:
            if result.invalid_rows is None or result.invalid_rows.empty:
                continue
            temp = result.invalid_rows.copy()
            for meta_col in INVALID_META_COLUMNS:
                if meta_col in temp.columns:
                    temp = temp.drop(columns=[meta_col])
            temp.insert(0, "row_index", temp.index)
            temp.insert(0, "rule_name", result.rule_name)
            temp.insert(1, "rule_type", result.rule_type)
            invalid_list.append(temp.reset_index(drop=True))
        if not invalid_list:
            return pd.DataFrame(columns=list(INVALID_META_COLUMNS))
        return pd.concat(invalid_list, ignore_index=True)

    @property
    def total_rows(self) -> int:
        return self.results[0].total_rows if self.results else 0

    @property
    def total_invalid_records(self) -> int:
        """异常记录数（规则 × 行，同一行命中多条规则会重复计数）。"""
        return sum(r.invalid_count for r in self.results)

    @property
    def invalid_row_count(self) -> int:
        """存在任意规则违规的数据行数（按原始行号去重）。"""
        invalid_indexes = set()
        for result in self.results:
            if result.invalid_rows is not None and not result.invalid_rows.empty:
                invalid_indexes.update(result.invalid_rows.index.tolist())
        return len(invalid_indexes)

    def get_quality_score(self) -> float:
        """质量评分（0-100）：所有规则通过率的加权平均值（默认权重相同）。"""
        if not self.results:
            return 0.0
        total_weight = sum(r.weight for r in self.results)
        if total_weight <= 0:
            return 0.0
        weighted_pass_rate = sum(r.pass_rate * r.weight for r in self.results) / total_weight
        return round(weighted_pass_rate * 100, 2)

    def get_quality_level(self) -> str:
        if not self.results:
            return "无数据"
        score = self.get_quality_score()
        if score >= 95:
            return "优秀"
        if score >= 85:
            return "良好"
        if score >= 70:
            return "一般"
        return "较差"

    def export_summary(self, path: Union[str, Path]) -> Path:
        """导出规则汇总表，支持 .csv / .xlsx。"""
        return self._export_dataframe(self.to_dataframe(), path)

    def export_invalid_rows(self, path: Union[str, Path]) -> Path:
        """导出异常明细，支持 .csv / .xlsx。"""
        return self._export_dataframe(self.get_all_invalid_rows(), path)

    def export_excel(self, path: Union[str, Path]) -> Path:
        """将规则汇总与异常明细写入同一个 Excel 文件的两个工作表。"""
        target = Path(path)
        if target.suffix.lower() not in (".xlsx",):
            raise ValueError(f"export_excel 仅支持 .xlsx 文件: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with pd.ExcelWriter(target, engine="openpyxl") as writer:
            self.to_dataframe().to_excel(writer, index=False, sheet_name="规则汇总")
            self.get_all_invalid_rows().to_excel(writer, index=False, sheet_name="异常明细")
        return target

    @staticmethod
    def _export_dataframe(df: pd.DataFrame, path: Union[str, Path]) -> Path:
        target = Path(path)
        suffix = target.suffix.lower()
        if suffix not in SUPPORTED_EXPORT_SUFFIXES:
            raise ValueError(f"不支持的导出格式: {target.suffix}，仅支持 .csv / .xlsx")
        target.parent.mkdir(parents=True, exist_ok=True)
        if suffix == ".csv":
            # utf-8-sig 便于 Excel 直接打开中文不乱码
            df.to_csv(target, index=False, encoding="utf-8-sig")
        else:
            df.to_excel(target, index=False, sheet_name="Sheet1")
        return target


# 兼容设计文档中的命名
DataQualityReport = QualityReport
