"""批量校验与调度执行：支持 CSV、Excel 与数据库表。

可配合外部定时任务（如 Windows 计划任务 / cron / APScheduler）周期性调用
run_batch，对多个数据源批量执行质量校验并导出报告。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union

import pandas as pd
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine

from .config_loader import ConfigSource, load_rule_config
from .engine import DataQualityRuleEngine
from .report import QualityReport

SUPPORTED_FILE_SUFFIXES = (".csv", ".xlsx", ".xls")


@dataclass
class BatchResult:
    """单个批量任务的执行结果摘要。"""

    task_name: str
    source: str
    rule_count: int
    total_rows: int
    invalid_row_count: int
    total_invalid_records: int
    quality_score: float
    quality_level: str
    report: QualityReport
    summary_path: Optional[str] = None
    detail_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_name": self.task_name,
            "source": self.source,
            "rule_count": self.rule_count,
            "total_rows": self.total_rows,
            "invalid_row_count": self.invalid_row_count,
            "total_invalid_records": self.total_invalid_records,
            "quality_score": self.quality_score,
            "quality_level": self.quality_level,
            "summary_path": self.summary_path,
            "detail_path": self.detail_path,
        }


def read_data_file(
    path: Union[str, Path], sheet_name: Optional[Union[str, int]] = 0
) -> pd.DataFrame:
    """读取 CSV / Excel 数据文件。"""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"数据文件不存在: {file_path}")
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        # 优先 UTF-8（含 BOM），失败后回退 GBK 以兼容中文 Windows 导出的 CSV
        try:
            return pd.read_csv(file_path, encoding="utf-8-sig")
        except UnicodeDecodeError:
            return pd.read_csv(file_path, encoding="gbk")
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(file_path, sheet_name=sheet_name)
    raise ValueError(
        f"不支持的文件格式: {file_path.suffix}，仅支持 {' / '.join(SUPPORTED_FILE_SUFFIXES)}"
    )


def read_database_table(
    db_url: str, table_name: str, engine: Optional[Engine] = None
) -> pd.DataFrame:
    """从数据库表读取数据（SQLAlchemy 连接串，如 sqlite:///demo.db）。"""
    db_engine = engine or create_engine(db_url)
    inspector = inspect(db_engine)
    if not inspector.has_table(table_name):
        raise ValueError(f"数据表不存在: {table_name}")
    return pd.read_sql_table(table_name, con=db_engine)


def validate_file(
    path: Union[str, Path],
    config: ConfigSource,
    sheet_name: Optional[Union[str, int]] = 0,
) -> QualityReport:
    """校验单个 CSV / Excel 文件。"""
    normalized = load_rule_config(config)
    df = read_data_file(path, sheet_name=sheet_name)
    engine = DataQualityRuleEngine(df)
    engine.add_rules(normalized["rules"])
    return engine.execute()


def validate_table(
    db_url: str, table_name: str, config: ConfigSource
) -> QualityReport:
    """校验单张数据库表。"""
    normalized = load_rule_config(config)
    df = read_database_table(db_url, table_name)
    engine = DataQualityRuleEngine(df)
    engine.add_rules(normalized["rules"])
    return engine.execute()


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', "_", name).strip().strip(".")
    return cleaned or "task"


def load_batch_tasks(tasks: Union[str, Path, Dict[str, Any], List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """加载批量任务定义，支持字典、任务列表或 JSON 文件路径。"""
    if isinstance(tasks, (str, Path)):
        path = Path(tasks)
        if not path.is_file():
            raise FileNotFoundError(f"批量任务文件不存在: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"批量任务文件不是合法 JSON: {path}: {exc}") from exc
    else:
        data = tasks
    if isinstance(data, list):
        task_list = data
    elif isinstance(data, dict):
        if "tasks" not in data:
            raise ValueError("批量任务配置缺少 tasks 字段")
        task_list = data["tasks"]
    else:
        raise ValueError("批量任务配置必须是列表或包含 tasks 字段的对象")
    if not isinstance(task_list, list):
        raise ValueError("tasks 字段必须是任务列表")
    return task_list


def run_batch(
    tasks: Union[str, Path, Dict[str, Any], List[Dict[str, Any]]],
    config: ConfigSource,
    export_dir: Optional[Union[str, Path]] = None,
) -> List[BatchResult]:
    """批量执行校验任务。

    每个任务支持两种来源：
      - 文件：{"name": "用户数据", "path": "data/users.csv", "sheet_name": 0}
      - 数据库表：{"name": "用户表", "db_url": "sqlite:///demo.db", "table_name": "users"}

    可统一指定 export_dir，或在单个任务中使用 export_dir 覆盖；指定后会导出
    每个任务的规则汇总与异常明细 CSV。
    """
    normalized_rules = load_rule_config(config)["rules"]
    task_list = load_batch_tasks(tasks)
    # 任务来自 JSON 文件时，相对路径优先相对于任务文件所在目录解析
    base_dir = Path(tasks).resolve().parent if isinstance(tasks, (str, Path)) else Path.cwd()
    batch_results: List[BatchResult] = []

    for index, task in enumerate(task_list, start=1):
        if not isinstance(task, dict):
            raise ValueError(f"第 {index} 个任务必须是对象")

        if task.get("path"):
            task_path = Path(task["path"])
            if not task_path.is_absolute():
                candidate = base_dir / task_path
                if candidate.is_file():
                    task_path = candidate
            df = read_data_file(task_path, sheet_name=task.get("sheet_name", 0))
            source = str(task["path"])
            default_name = Path(task["path"]).stem
        elif task.get("db_url") and task.get("table_name"):
            df = read_database_table(task["db_url"], task["table_name"])
            source = f"{task['db_url']}#{task['table_name']}"
            default_name = str(task["table_name"])
        else:
            raise ValueError(
                f"第 {index} 个任务缺少数据源：需要 path 或 db_url + table_name"
            )

        task_name = str(task.get("name") or default_name)
        engine = DataQualityRuleEngine(df)
        engine.add_rules(normalized_rules)
        report = engine.execute()

        task_export_dir = task.get("export_dir", export_dir)
        summary_path = None
        detail_path = None
        if task_export_dir is not None:
            target_dir = Path(task_export_dir)
            safe_name = _safe_filename(task_name)
            summary_path = str(
                report.export_summary(target_dir / f"{safe_name}_规则汇总.csv")
            )
            detail_path = str(
                report.export_invalid_rows(target_dir / f"{safe_name}_异常明细.csv")
            )

        batch_results.append(
            BatchResult(
                task_name=task_name,
                source=source,
                rule_count=len(normalized_rules),
                total_rows=report.total_rows,
                invalid_row_count=report.invalid_row_count,
                total_invalid_records=report.total_invalid_records,
                quality_score=report.get_quality_score(),
                quality_level=report.get_quality_level(),
                report=report,
                summary_path=summary_path,
                detail_path=detail_path,
            )
        )
    return batch_results


def batch_results_to_dataframe(results: Iterable[BatchResult]) -> pd.DataFrame:
    columns = [
        "task_name",
        "source",
        "rule_count",
        "total_rows",
        "invalid_row_count",
        "total_invalid_records",
        "quality_score",
        "quality_level",
        "summary_path",
        "detail_path",
    ]
    return pd.DataFrame([r.to_dict() for r in results], columns=columns)
