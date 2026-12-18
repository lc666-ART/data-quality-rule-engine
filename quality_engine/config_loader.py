"""规则配置加载与保存：支持字典、JSON 文件与 JSON 字符串。

对应设计文档中的 RuleConfig 模块。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Union

import pandas as pd

from .engine import DataQualityRuleEngine
from .report import QualityReport
from .rules import Rule, rule_to_json_dict

ConfigSource = Union[Dict[str, Any], str, Path]


def _read_json(config: Union[str, Path]) -> Any:
    path: Union[str, Path]
    if isinstance(config, Path):
        if not config.is_file():
            raise FileNotFoundError(f"规则配置文件不存在: {config}")
        raw_text = config.read_text(encoding="utf-8")
        path = config
    else:
        candidate = Path(config)
        if candidate.is_file():
            raw_text = candidate.read_text(encoding="utf-8")
            path = candidate
        elif config.lstrip().startswith(("{", "[")):
            raw_text = config
            path = "JSON 字符串"
        else:
            raise FileNotFoundError(f"规则配置文件不存在: {config}")
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"规则配置不是合法 JSON: {path}: {exc}") from exc


def normalize_config(data: Any) -> Dict[str, Any]:
    """校验规则配置结构并返回标准化后的配置字典。"""
    if not isinstance(data, dict):
        raise ValueError('规则配置顶层必须是对象，例如 {"rules": [...]}')
    if "rules" not in data:
        raise ValueError("规则配置缺少 rules 字段")
    raw_rules = data["rules"]
    if not isinstance(raw_rules, list):
        raise ValueError("rules 字段必须是规则列表")

    normalized_rules: List[Dict[str, Any]] = []
    seen_names = set()
    for index, raw_rule in enumerate(raw_rules, start=1):
        if not isinstance(raw_rule, dict):
            raise ValueError(f"第 {index} 条规则必须是对象")
        rule = Rule.from_dict(raw_rule)
        if rule.rule_name in seen_names:
            raise ValueError(f"规则名称重复: {rule.rule_name}")
        seen_names.add(rule.rule_name)
        normalized_rules.append(rule.to_dict())
    return {"rules": normalized_rules}


def load_rule_config(config: ConfigSource) -> Dict[str, Any]:
    """加载规则配置。

    支持三种输入：字典、JSON 文件路径、JSON 字符串。
    返回标准化后的 {"rules": [...]} 字典。
    """
    if isinstance(config, dict):
        data: Any = config
    elif isinstance(config, (str, Path)):
        data = _read_json(config)
    else:
        raise TypeError("config 必须是字典、JSON 字符串或 JSON 文件路径")
    return normalize_config(data)


def build_engine_by_config(df: pd.DataFrame, config: ConfigSource) -> DataQualityRuleEngine:
    """按配置创建并装配规则引擎（不执行）。"""
    normalized = load_rule_config(config)
    engine = DataQualityRuleEngine(df)
    engine.add_rules(normalized["rules"])
    return engine


def run_engine_by_config(df: pd.DataFrame, config: ConfigSource) -> QualityReport:
    """按配置执行校验并返回质量报告。"""
    engine = build_engine_by_config(df, config)
    return engine.execute()


def save_rule_config(
    config: Union[Dict[str, Any], List[Dict[str, Any]]],
    path: Union[str, Path],
) -> Path:
    """保存规则配置到 JSON 文件。"""
    if isinstance(config, list):
        config = {"rules": config}
    normalized = normalize_config(config)
    rules = [rule_to_json_dict(Rule.from_dict(rule)) for rule in normalized["rules"]]
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"rules": rules}, ensure_ascii=False, indent=2)
    target.write_text(payload, encoding="utf-8")
    return target
