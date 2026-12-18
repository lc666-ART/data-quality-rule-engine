"""批量校验与调度执行：支持 CSV、Excel 与数据库表。

可配合外部定时任务（如 Windows 计划任务 / cron / APScheduler）周期性调用
run_batch，对多个数据源批量执行质量校验并导出报告。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Union

import pandas as pd
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine

from .config_loader import ConfigSource, load_rule_config
from .engine import DataQualityRuleEngine
from .report import QualityReport, RuleResult
from .rules import (
    RULE_CHECKERS,
    Rule,
    build_message,
    get_referenced_columns,
)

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


def _read_csv_columns(path: Path) -> List[str]:
    for encoding in ("utf-8-sig", "gb18030", "gbk"):
        try:
            header = pd.read_csv(path, encoding=encoding, nrows=0)
            return [str(column) for column in header.columns]
        except UnicodeDecodeError:
            continue
        except pd.errors.EmptyDataError as exc:
            raise ValueError(f"CSV 文件为空或缺少表头: {path}") from exc
    raise ValueError("CSV 文件编码无法识别，请使用 UTF-8 或 GBK 编码")


def _iter_csv_chunks(path: Path, chunk_size: int) -> Iterator[pd.DataFrame]:
    """按块读取 CSV，自动兼容 UTF-8 / GB18030 / GBK 编码。"""
    last_error: Optional[UnicodeDecodeError] = None
    for encoding in ("utf-8-sig", "gb18030", "gbk"):
        try:
            with pd.read_csv(path, encoding=encoding, chunksize=chunk_size) as reader:
                iterator = iter(reader)
                try:
                    first_chunk = next(iterator)
                except StopIteration:
                    return
                yield first_chunk
                yield from iterator
                return
        except UnicodeDecodeError as exc:
            last_error = exc
            continue
    raise ValueError("CSV 文件编码无法识别，请使用 UTF-8 或 GBK 编码") from last_error


def _find_duplicate_values(
    path: Path, unique_columns: List[str], chunk_size: int
) -> Dict[str, set]:
    """第一遍扫描：跨分块统计出现重复的值（忽略空值）。"""
    duplicates: Dict[str, set] = {column: set() for column in unique_columns}
    seen: Dict[str, set] = {column: set() for column in unique_columns}
    if not unique_columns:
        return duplicates
    for chunk in _iter_csv_chunks(path, chunk_size):
        for column in unique_columns:
            series = chunk[column].dropna()
            if series.empty:
                continue
            chunk_values = set(series.unique())
            duplicates[column].update(chunk_values & seen[column])
            duplicates[column].update(set(series[series.duplicated(keep=False)].unique()))
            seen[column].update(chunk_values)
    return duplicates


def validate_file_chunked(
    path: Union[str, Path],
    config: ConfigSource,
    chunk_size: int = 10000,
) -> QualityReport:
    """分块校验大 CSV 文件，结果与一次性整表校验保持一致。

    采用两遍扫描：第一遍统计 ``unique`` 规则的跨块重复值，第二遍逐块执行
    其余规则并累加异常明细，避免一次性将整个文件读入内存。
    ``custom`` 规则会在每个分块上独立执行，涉及全局统计的逻辑请使用整表校验。
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"数据文件不存在: {file_path}")
    if file_path.suffix.lower() != ".csv":
        raise ValueError("分块校验目前仅支持 .csv 文件，Excel 数据请使用 validate_file")
    if not isinstance(chunk_size, int) or isinstance(chunk_size, bool) or chunk_size <= 0:
        raise ValueError("chunk_size 必须是大于 0 的整数")

    rules = [Rule.from_dict(rule) for rule in load_rule_config(config)["rules"]]
    columns = _read_csv_columns(file_path)
    for rule in rules:
        for column in get_referenced_columns(rule):
            if column not in columns:
                raise ValueError(f"规则「{rule.rule_name}」引用的字段不存在: {column}")

    enabled_rules = [rule for rule in rules if rule.enabled]
    unique_columns: List[str] = []
    for rule in enabled_rules:
        if rule.rule_type == "unique" and rule.column and rule.column not in unique_columns:
            unique_columns.append(rule.column)
    duplicates = _find_duplicate_values(file_path, unique_columns, chunk_size)

    invalid_counts: Dict[str, int] = {rule.rule_name: 0 for rule in enabled_rules}
    invalid_parts: Dict[str, List[pd.DataFrame]] = {rule.rule_name: [] for rule in enabled_rules}
    total_rows = 0
    row_offset = 0
    for chunk in _iter_csv_chunks(file_path, chunk_size):
        chunk = chunk.copy()
        chunk.index = range(row_offset, row_offset + len(chunk))
        total_rows += len(chunk)
        row_offset += len(chunk)
        for rule in enabled_rules:
            if rule.rule_type == "unique":
                unique_column = rule.column
                if unique_column is None:
                    raise ValueError(f"规则「{rule.rule_name}」缺少校验字段")
                series = chunk[unique_column]
                mask = (
                    (series.notna() & series.isin(duplicates[unique_column]))
                    .fillna(False)
                    .astype(bool)
                )
            else:
                checker = RULE_CHECKERS.get(rule.rule_type)
                if checker is None:
                    raise ValueError(f"不支持的校验规则类型: {rule.rule_type}")
                try:
                    mask = checker(chunk, rule)
                except (TypeError, ValueError) as exc:
                    raise type(exc)(f"规则「{rule.rule_name}」执行失败: {exc}") from exc
                except KeyError as exc:
                    raise ValueError(
                        f"规则「{rule.rule_name}」引用的字段不存在: {rule.column}"
                    ) from exc
                if not isinstance(mask, pd.Series):
                    raise TypeError(f"规则「{rule.rule_name}」的校验结果必须是 pandas.Series")
                if len(mask) != len(chunk):
                    raise ValueError(f"规则「{rule.rule_name}」的校验结果长度与数据行数不一致")
                if not mask.index.equals(chunk.index):
                    mask = pd.Series(mask.to_numpy(), index=chunk.index)
                if mask.isna().any():
                    mask = mask.fillna(False)
                mask = mask.astype(bool)

            invalid_count = int(mask.sum())
            if invalid_count:
                invalid_counts[rule.rule_name] += invalid_count
                invalid_parts[rule.rule_name].append(chunk[mask].copy())

    report = QualityReport()
    for rule in enabled_rules:
        parts = invalid_parts[rule.rule_name]
        invalid_rows = pd.concat(parts) if parts else pd.DataFrame(columns=columns)
        report.add_result(
            RuleResult(
                rule_name=rule.rule_name,
                rule_type=rule.rule_type,
                column=rule.column,
                total_rows=total_rows,
                invalid_count=invalid_counts[rule.rule_name],
                invalid_rows=invalid_rows,
                message=build_message(rule),
                severity=rule.severity,
                weight=rule.weight,
            )
        )
    return report


def validate_table(db_url: str, table_name: str, config: ConfigSource) -> QualityReport:
    """校验单张数据库表。"""
    normalized = load_rule_config(config)
    df = read_database_table(db_url, table_name)
    engine = DataQualityRuleEngine(df)
    engine.add_rules(normalized["rules"])
    return engine.execute()


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', "_", name).strip().strip(".")
    return cleaned or "task"


def load_batch_tasks(
    tasks: Union[str, Path, Dict[str, Any], List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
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
            raise ValueError(f"第 {index} 个任务缺少数据源：需要 path 或 db_url + table_name")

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
            summary_path = str(report.export_summary(target_dir / f"{safe_name}_规则汇总.csv"))
            detail_path = str(report.export_invalid_rows(target_dir / f"{safe_name}_异常明细.csv"))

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
