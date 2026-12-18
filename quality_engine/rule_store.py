"""规则管理模块：基于 JSON 文件的规则增删改查（CRUD）持久化。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .config_loader import normalize_config
from .rules import Rule, rule_to_json_dict

_UNSET = object()


class RuleStore:
    """将校验规则保存到 JSON 文件，并提供增删改查接口。"""

    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._save_rules([])

    def _load_rules(self) -> List[Rule]:
        try:
            raw_data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"规则文件不是合法 JSON: {self.path}: {exc}") from exc
        normalized = normalize_config(raw_data)
        return [Rule.from_dict(rule) for rule in normalized["rules"]]

    def _save_rules(self, rules: List[Rule]) -> None:
        payload = {"rules": [rule_to_json_dict(rule) for rule in rules]}
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        # 先写临时文件再原子替换，避免写入中断导致规则文件损坏
        temp_path = self.path.with_name(f"{self.path.name}.tmp")
        temp_path.write_text(text, encoding="utf-8")
        os.replace(temp_path, self.path)

    def list_rules(self) -> List[Dict[str, Any]]:
        return [rule.to_dict() for rule in self._load_rules()]

    def get_rule(self, rule_name: str) -> Optional[Dict[str, Any]]:
        for rule in self._load_rules():
            if rule.rule_name == rule_name:
                return rule.to_dict()
        return None

    def add_rule(
        self,
        rule_name: str,
        rule_type: str,
        column: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
        description: str = "",
    ) -> Dict[str, Any]:
        rules = self._load_rules()
        rule = Rule(
            rule_name=rule_name,
            rule_type=rule_type,
            column=column,
            params={} if params is None else params,
            enabled=enabled,
            description=description,
        )
        if any(existing.rule_name == rule.rule_name for existing in rules):
            raise ValueError(f"规则名称已存在: {rule.rule_name}")
        self._save_rules([*rules, rule])
        return rule.to_dict()

    def update_rule(
        self,
        rule_name: str,
        *,
        new_rule_name: Optional[str] = None,
        rule_type: Optional[str] = None,
        column: Any = _UNSET,
        params: Any = _UNSET,
        enabled: Any = _UNSET,
        description: Any = _UNSET,
    ) -> Dict[str, Any]:
        rules = self._load_rules()
        target_index: Optional[int] = None
        for index, rule in enumerate(rules):
            if rule.rule_name == rule_name:
                target_index = index
                break
        if target_index is None:
            raise KeyError(f"规则不存在: {rule_name}")

        current = rules[target_index]
        updated = Rule(
            rule_name=current.rule_name if new_rule_name is None else new_rule_name,
            rule_type=current.rule_type if rule_type is None else rule_type,
            column=current.column if column is _UNSET else column,
            params=current.params if params is _UNSET else params,
            enabled=current.enabled if enabled is _UNSET else enabled,
            description=current.description if description is _UNSET else description,
        )
        if updated.rule_name != current.rule_name and any(
            rule.rule_name == updated.rule_name for rule in rules
        ):
            raise ValueError(f"规则名称已存在: {updated.rule_name}")
        rules[target_index] = updated
        self._save_rules(rules)
        return updated.to_dict()

    def delete_rule(self, rule_name: str) -> bool:
        rules = self._load_rules()
        remaining = [rule for rule in rules if rule.rule_name != rule_name]
        if len(remaining) == len(rules):
            return False
        self._save_rules(remaining)
        return True

    def to_config(self) -> Dict[str, Any]:
        return {"rules": [rule.to_dict() for rule in self._load_rules()]}
