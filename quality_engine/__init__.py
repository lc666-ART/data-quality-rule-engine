"""数据质量校验规则引擎。

对外导出核心类与常用函数，便于按如下方式使用：

    from quality_engine import DataQualityRuleEngine, run_engine_by_config
"""

from .batch import (
    BatchResult,
    batch_results_to_dataframe,
    load_batch_tasks,
    read_data_file,
    read_database_table,
    run_batch,
    validate_file,
    validate_file_chunked,
    validate_table,
)
from .config_loader import (
    build_engine_by_config,
    load_rule_config,
    normalize_config,
    run_engine_by_config,
    save_rule_config,
)
from .engine import DataQualityRuleEngine
from .history import ReportHistoryStore, comparison_to_dataframe
from .report import DataQualityReport, QualityReport, RuleResult
from .rule_store import RuleStore, SqliteRuleStore
from .rules import (
    RULE_CHECKERS,
    SEVERITY_LABELS,
    SEVERITY_LEVELS,
    SUPPORTED_RULE_TYPES,
    Rule,
)

__all__ = [
    "BatchResult",
    "DataQualityReport",
    "DataQualityRuleEngine",
    "QualityReport",
    "RULE_CHECKERS",
    "ReportHistoryStore",
    "Rule",
    "RuleResult",
    "RuleStore",
    "SqliteRuleStore",
    "SEVERITY_LABELS",
    "SEVERITY_LEVELS",
    "SUPPORTED_RULE_TYPES",
    "batch_results_to_dataframe",
    "build_engine_by_config",
    "comparison_to_dataframe",
    "load_batch_tasks",
    "load_rule_config",
    "normalize_config",
    "read_data_file",
    "read_database_table",
    "run_batch",
    "run_engine_by_config",
    "save_rule_config",
    "validate_file",
    "validate_file_chunked",
    "validate_table",
]
