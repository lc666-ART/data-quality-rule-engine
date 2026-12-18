import os

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from quality_engine import read_database_table, validate_table

MYSQL_URL = os.environ.get("QUALITY_ENGINE_MYSQL_URL")
POSTGRES_URL = os.environ.get("QUALITY_ENGINE_POSTGRES_URL")

RULES_CONFIG = {
    "rules": [
        {"rule_name": "ID非空", "rule_type": "not_null", "column": "user_id"},
        {
            "rule_name": "年龄范围",
            "rule_type": "range",
            "column": "age",
            "params": {"min": 0, "max": 120},
        },
    ]
}


def _exercise_database(db_url: str, table_name: str) -> None:
    engine = create_engine(db_url)
    df = pd.DataFrame({"user_id": ["U1", "U2", None], "age": [20, 200, 30]})
    with engine.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
    df.to_sql(table_name, engine, index=False)
    try:
        loaded = read_database_table(db_url, table_name)
        assert len(loaded) == 3
        report = validate_table(db_url, table_name, RULES_CONFIG)
        assert report.total_rows == 3
        assert [result.invalid_count for result in report.results] == [1, 1]
        assert report.get_quality_score() == 66.67
    finally:
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
        engine.dispose()


@pytest.mark.integration
@pytest.mark.skipif(not MYSQL_URL, reason="未配置 QUALITY_ENGINE_MYSQL_URL，跳过 MySQL 集成测试")
def test_mysql_database_validation():
    assert MYSQL_URL is not None
    _exercise_database(MYSQL_URL, "qe_test_users")


@pytest.mark.integration
@pytest.mark.skipif(
    not POSTGRES_URL,
    reason="未配置 QUALITY_ENGINE_POSTGRES_URL，跳过 PostgreSQL 集成测试",
)
def test_postgres_database_validation():
    assert POSTGRES_URL is not None
    _exercise_database(POSTGRES_URL, "qe_test_users")
