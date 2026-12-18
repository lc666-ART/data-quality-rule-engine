"""校验报告历史存储与对比（SQLite）。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Union

import pandas as pd

from .report import QualityReport

COMPARISON_COLUMNS = [
    "rule_name",
    "baseline_pass_rate",
    "current_pass_rate",
    "pass_rate_delta",
    "baseline_invalid_count",
    "current_invalid_count",
    "invalid_count_delta",
    "status",
]


class ReportHistoryStore:
    """将每次校验结果摘要保存到 SQLite，并支持两次结果对比。"""

    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    dataset_name TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    rule_count INTEGER NOT NULL,
                    total_rows INTEGER NOT NULL,
                    invalid_row_count INTEGER NOT NULL,
                    total_invalid_records INTEGER NOT NULL,
                    quality_score REAL NOT NULL,
                    quality_level TEXT NOT NULL,
                    summary_json TEXT NOT NULL
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save_run(
        self,
        report: QualityReport,
        dataset_name: str,
        source: str = "",
        created_at: Optional[str] = None,
    ) -> int:
        """保存一次校验结果，返回历史记录 ID。"""
        if not isinstance(report, QualityReport):
            raise TypeError("report 必须是 QualityReport")
        timestamp = created_at or datetime.now().isoformat(timespec="seconds")
        summary_json = report.to_dataframe().to_json(orient="records", force_ascii=False)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO runs (
                    created_at, dataset_name, source, rule_count, total_rows,
                    invalid_row_count, total_invalid_records, quality_score,
                    quality_level, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    dataset_name,
                    source,
                    len(report.results),
                    report.total_rows,
                    report.invalid_row_count,
                    report.total_invalid_records,
                    report.get_quality_score(),
                    report.get_quality_level(),
                    summary_json,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("保存历史记录失败：未返回记录 ID")
            return int(cursor.lastrowid)

    def list_runs(self, limit: int = 50) -> List[Dict[str, Any]]:
        """按记录 ID 倒序列出历史运行摘要。"""
        if limit <= 0:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, dataset_name, source, rule_count, total_rows,
                       invalid_row_count, total_invalid_records, quality_score, quality_level
                FROM runs
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_run(self, run_id: int) -> Optional[Dict[str, Any]]:
        """获取单条历史记录（包含逐规则汇总）。"""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (int(run_id),)).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["summary"] = json.loads(data.pop("summary_json"))
        return data

    @staticmethod
    def _run_meta(run: Dict[str, Any]) -> Dict[str, Any]:
        keys = (
            "id",
            "created_at",
            "dataset_name",
            "source",
            "rule_count",
            "total_rows",
            "invalid_row_count",
            "total_invalid_records",
            "quality_score",
            "quality_level",
        )
        return {key: run.get(key) for key in keys}

    def compare_runs(self, baseline_id: int, current_id: int) -> Dict[str, Any]:
        """对比两次历史校验结果。

        返回基线/当前摘要、评分与异常行变化，以及逐规则通过率变化明细。
        """
        baseline = self.get_run(baseline_id)
        current = self.get_run(current_id)
        if baseline is None:
            raise ValueError(f"历史记录不存在: {baseline_id}")
        if current is None:
            raise ValueError(f"历史记录不存在: {current_id}")

        baseline_rules = {str(item["rule_name"]): item for item in baseline["summary"]}
        current_rules = {str(item["rule_name"]): item for item in current["summary"]}
        rule_names = list(dict.fromkeys([*baseline_rules.keys(), *current_rules.keys()]))

        rule_diffs: List[Dict[str, Any]] = []
        for name in rule_names:
            base_rule = baseline_rules.get(name)
            curr_rule = current_rules.get(name)
            base_rate = float(base_rule["pass_rate"]) if base_rule is not None else None
            curr_rate = float(curr_rule["pass_rate"]) if curr_rule is not None else None
            base_invalid = (
                int(base_rule["invalid_count"])
                if base_rule is not None and "invalid_count" in base_rule
                else None
            )
            curr_invalid = (
                int(curr_rule["invalid_count"])
                if curr_rule is not None and "invalid_count" in curr_rule
                else None
            )
            if base_rule is None:
                status = "added"
            elif curr_rule is None:
                status = "removed"
            elif base_rate is not None and curr_rate is not None:
                if curr_rate > base_rate:
                    status = "improved"
                elif curr_rate < base_rate:
                    status = "regressed"
                else:
                    status = "unchanged"
            else:
                status = "unchanged"
            rule_diffs.append(
                {
                    "rule_name": name,
                    "baseline_pass_rate": base_rate,
                    "current_pass_rate": curr_rate,
                    "pass_rate_delta": (
                        round(curr_rate - base_rate, 4)
                        if base_rate is not None and curr_rate is not None
                        else None
                    ),
                    "baseline_invalid_count": base_invalid,
                    "current_invalid_count": curr_invalid,
                    "invalid_count_delta": (
                        curr_invalid - base_invalid
                        if base_invalid is not None and curr_invalid is not None
                        else None
                    ),
                    "status": status,
                }
            )

        return {
            "baseline": self._run_meta(baseline),
            "current": self._run_meta(current),
            "score_delta": round(
                float(current["quality_score"]) - float(baseline["quality_score"]), 2
            ),
            "invalid_row_delta": int(current["invalid_row_count"])
            - int(baseline["invalid_row_count"]),
            "total_invalid_records_delta": int(current["total_invalid_records"])
            - int(baseline["total_invalid_records"]),
            "rules": rule_diffs,
        }


def comparison_to_dataframe(comparison: Dict[str, Any]) -> pd.DataFrame:
    """将 compare_runs 的规则明细转换为 DataFrame。"""
    return pd.DataFrame(comparison.get("rules", []), columns=COMPARISON_COLUMNS)
