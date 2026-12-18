import json

import pandas as pd
import pytest

from quality_engine import (
    Rule,
    RuleStore,
    build_engine_by_config,
    load_rule_config,
    run_engine_by_config,
    save_rule_config,
)
from quality_engine.rules import rule_to_json_dict


def sample_config():
    return {
        "rules": [
            {"rule_name": "非空", "rule_type": "not_null", "column": "a"},
            {
                "rule_name": "范围",
                "rule_type": "range",
                "column": "a",
                "params": {"min": 0, "max": 10},
            },
        ]
    }


def test_load_rule_config_from_dict_and_defaults():
    normalized = load_rule_config(sample_config())
    assert normalized["rules"][0]["enabled"] is True
    assert normalized["rules"][0]["params"] == {}
    assert normalized["rules"][0]["description"] == ""
    assert normalized["rules"][1]["params"] == {"min": 0, "max": 10}


def test_load_rule_config_from_json_file_and_string(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(sample_config(), ensure_ascii=False), encoding="utf-8")
    from_file = load_rule_config(path)
    from_str_path = load_rule_config(str(path))
    from_json_str = load_rule_config(json.dumps(sample_config(), ensure_ascii=False))
    assert from_file == from_str_path == from_json_str


def test_load_rule_config_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_rule_config(tmp_path / "missing.json")
    with pytest.raises(FileNotFoundError):
        load_rule_config("not_a_path_or_json")
    with pytest.raises(ValueError, match="顶层必须是对象"):
        load_rule_config("[]")
    with pytest.raises(ValueError, match="缺少 rules"):
        load_rule_config({})
    with pytest.raises(ValueError, match="规则列表"):
        load_rule_config({"rules": {}})
    with pytest.raises(ValueError, match="必须是对象"):
        load_rule_config({"rules": ["x"]})
    with pytest.raises(ValueError, match="规则名称重复"):
        load_rule_config(
            {
                "rules": [
                    {"rule_name": "dup", "rule_type": "not_null", "column": "a"},
                    {"rule_name": "dup", "rule_type": "not_null", "column": "a"},
                ]
            }
        )
    bad_path = tmp_path / "bad.json"
    bad_path.write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError, match="不是合法 JSON"):
        load_rule_config(bad_path)
    with pytest.raises(TypeError, match="必须是字典"):
        load_rule_config(123)


def test_save_and_reload_rule_config(tmp_path):
    path = tmp_path / "nested" / "rules.json"
    saved = save_rule_config(sample_config(), path)
    assert saved == path
    assert path.is_file()
    reloaded = load_rule_config(path)
    assert [r["rule_name"] for r in reloaded["rules"]] == ["非空", "范围"]
    assert reloaded["rules"][1]["params"] == {"min": 0, "max": 10}

    path2 = tmp_path / "rules2.json"
    save_rule_config(sample_config()["rules"], path2)
    assert len(load_rule_config(path2)["rules"]) == 2


def test_save_rule_config_rejects_callable_and_invalid(tmp_path):
    custom_config = {
        "rules": [
            {
                "rule_name": "custom",
                "rule_type": "custom",
                "params": {"func": lambda df: df["a"] > 0},
            }
        ]
    }
    with pytest.raises(ValueError, match="无法写入 JSON"):
        save_rule_config(custom_config, tmp_path / "rules.json")
    with pytest.raises(ValueError, match="缺少 rules"):
        save_rule_config({}, tmp_path / "rules.json")


def test_custom_rule_cannot_be_loaded_from_json():
    with pytest.raises(ValueError, match="func"):
        load_rule_config(
            {"rules": [{"rule_name": "custom", "rule_type": "custom", "params": {}}]}
        )


def test_rule_dataclass_roundtrip():
    rule = Rule("范围", "range", "age", {"min": 0, "max": 120})
    restored = Rule.from_dict(rule.to_dict())
    assert restored.to_dict() == rule.to_dict()
    with pytest.raises(ValueError, match="必须是字典"):
        Rule.from_dict("bad")


def test_rule_to_json_dict_rejects_callable():
    rule = Rule("自定义", "custom", params={"func": lambda df: df["a"] > 0})
    with pytest.raises(ValueError, match="无法写入 JSON 配置"):
        rule_to_json_dict(rule)


def test_build_engine_by_config_and_run():
    df = pd.DataFrame({"a": [1, 20, None]})
    engine = build_engine_by_config(df, sample_config())
    assert [rule.rule_name for rule in engine.rules] == ["非空", "范围"]
    report = engine.execute()
    assert report.results[0].invalid_count == 1
    assert report.results[1].invalid_count == 2


def test_run_engine_by_config_with_unsupported_column():
    df = pd.DataFrame({"b": [1]})
    with pytest.raises(ValueError, match="字段不存在"):
        run_engine_by_config(df, sample_config())


def test_rule_store_crud(tmp_path):
    store_path = tmp_path / "rules.json"
    store = RuleStore(store_path)
    assert store_path.is_file()
    assert store.list_rules() == []

    added = store.add_rule(
        "年龄范围", "range", "age", {"min": 0, "max": 120}, description="年龄"
    )
    assert added["rule_name"] == "年龄范围"
    assert store.get_rule("年龄范围")["params"] == {"min": 0, "max": 120}
    assert store.get_rule("不存在") is None

    with pytest.raises(ValueError, match="已存在"):
        store.add_rule("年龄范围", "not_null", "age")

    updated = store.update_rule(
        "年龄范围", params={"min": 1, "max": 100}, enabled=False
    )
    assert updated["params"] == {"min": 1, "max": 100}
    assert updated["enabled"] is False
    assert updated["description"] == "年龄"

    renamed = store.update_rule("年龄范围", new_rule_name="年龄校验", rule_type="range")
    assert renamed["rule_name"] == "年龄校验"
    assert store.get_rule("年龄范围") is None

    store.add_rule("邮箱", "regex", "email", {"pattern": r"^.+@.+$"})
    with pytest.raises(ValueError, match="已存在"):
        store.update_rule("邮箱", new_rule_name="年龄校验")

    # 持久化：新实例读取一致
    reloaded_store = RuleStore(store_path)
    assert [r["rule_name"] for r in reloaded_store.list_rules()] == ["年龄校验", "邮箱"]
    assert reloaded_store.to_config()["rules"][0]["enabled"] is False

    assert store.delete_rule("邮箱") is True
    assert store.delete_rule("邮箱") is False
    assert [r["rule_name"] for r in store.list_rules()] == ["年龄校验"]
    # 原子写入不应遗留临时文件
    assert not list(tmp_path.glob("*.tmp"))


def test_rule_store_validation_and_missing(tmp_path):
    store = RuleStore(tmp_path / "rules.json")
    with pytest.raises(ValueError, match="min 不能大于 max"):
        store.add_rule("范围", "range", "age", {"min": 10, "max": 1})
    assert store.list_rules() == []
    with pytest.raises(KeyError, match="规则不存在"):
        store.update_rule("不存在", enabled=False)
    with pytest.raises(ValueError, match="无法写入 JSON"):
        store.add_rule("自定义", "custom", params={"func": lambda df: df["a"] > 0})
    assert store.list_rules() == []


def test_rule_store_works_with_engine(tmp_path):
    store = RuleStore(tmp_path / "rules.json")
    store.add_rule("非空", "not_null", "user_id")
    store.add_rule("唯一", "unique", "user_id")
    df = pd.DataFrame({"user_id": ["U1", "U1", None]})
    report = run_engine_by_config(df, store.to_config())
    assert [r.invalid_count for r in report.results] == [1, 2]


def test_rule_store_corrupt_file(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text("{bad", encoding="utf-8")
    store = RuleStore(path)
    with pytest.raises(ValueError, match="不是合法 JSON"):
        store.list_rules()
