# 数据质量校验规则引擎（Data Quality Rule Engine）

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.36%2B-FF4B4B?logo=streamlit&logoColor=white)
![Tests](https://img.shields.io/badge/tests-62%20passed-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)

一个面向数据分析与数据治理场景的**轻量级数据质量校验规则引擎**：支持规则配置化、多类型校验、批量执行、质量评分、异常明细导出与可视化页面，可直接作为独立 Python 模块嵌入数据清洗流程，也可作为毕设 / 作品集项目演示。

![数据校验页面](docs/screenshots/data_validation_tab.jpg)

## 功能特性

- **规则配置化**：支持字典、JSON 文件、JSON 字符串配置规则，规则与代码解耦
- **6 类内置规则**：非空（`not_null`）、唯一（`unique`）、范围（`range`）、正则（`regex`）、枚举（`enum`）、自定义（`custom`）
- **规则管理**：基于 JSON 文件的规则增删改查（新增、编辑参数、改名、启停、删除），并提供原子写入保护
- **质量报告**：输出规则汇总表、异常明细、整体质量评分与等级
- **异常定位**：异常明细附带 `rule_name`、`rule_type`、`row_index`，便于回源排查
- **多格式导出**：规则汇总与异常明细支持 CSV / Excel 导出
- **批量执行**：支持对多个 CSV、Excel、数据库表批量校验并导出报告
- **可视化页面**：Streamlit 页面提供指标卡片、质量洞察横幅、通过率图表、汇总表、异常明细筛选、报告下载与规则管理
- **工程化**：pytest 自动化测试、命令行入口、GitHub Actions CI、Docker 部署

## 系统架构

```mermaid
flowchart LR
    A["输入数据<br/>DataFrame / CSV / Excel / 数据库表"] --> B["RuleConfig<br/>加载并校验规则配置"]
    B --> C["RuleEngine<br/>逐条执行规则"]
    C --> D["Rule<br/>not_null / unique / range<br/>regex / enum / custom"]
    D --> E["DataQualityReport<br/>汇总 + 异常明细 + 质量评分"]
    E --> F["CSV / Excel 导出"]
    E --> G["Streamlit 可视化"]
    B --> H["RuleStore<br/>规则增删改查"]
    H --> B
```

### 核心模块

| 模块 | 文件 | 作用 |
| --- | --- | --- |
| Rule | [quality_engine/rules.py](quality_engine/rules.py) | 定义单条规则、参数校验、各类规则异常判定 |
| RuleEngine | [quality_engine/engine.py](quality_engine/engine.py) | 注册规则、逐条执行、汇总结果 |
| DataQualityReport | [quality_engine/report.py](quality_engine/report.py) | 保存每条规则结果与异常明细、计算评分、导出报告 |
| RuleConfig | [quality_engine/config_loader.py](quality_engine/config_loader.py) | 字典 / JSON 规则配置加载与保存 |
| RuleStore | [quality_engine/rule_store.py](quality_engine/rule_store.py) | JSON 规则库增删改查持久化 |
| Batch | [quality_engine/batch.py](quality_engine/batch.py) | CSV / Excel / 数据库表批量校验 |
| CLI | [quality_engine/main.py](quality_engine/main.py) | `demo` / `validate` / `batch` 命令 |
| UI | [streamlit_app.py](streamlit_app.py) | Streamlit 可视化页面 |

## 规则类型说明

| 规则类型 | 说明 | 必填 `column` | `params` 参数 |
| --- | --- | --- | --- |
| `not_null` | 非空校验 | 是 | 无 |
| `unique` | 唯一性校验（忽略空值，重复出现的所有行均标记异常） | 是 | 无 |
| `range` | 数值范围校验 | 是 | `min` / `max` 至少提供一项 |
| `regex` | 正则格式校验（从头匹配） | 是 | `pattern` |
| `enum` | 枚举值校验（忽略空值） | 是 | `values` 非空列表 |
| `custom` | 自定义规则 `func(df) -> bool Series`，`True` 表示异常 | 否 | `func`，可选 `message` |

> 说明：`range` 规则会把空值、无法转为数值的内容以及越界数值都判为异常；`unique` / `regex` / `enum` 会忽略空值，空值约束交由 `not_null` 规则处理。

### 规则配置示例

```json
{
  "rules": [
    {
      "rule_name": "用户ID非空校验",
      "rule_type": "not_null",
      "column": "user_id",
      "params": {}
    },
    {
      "rule_name": "年龄范围校验",
      "rule_type": "range",
      "column": "age",
      "params": {"min": 0, "max": 120}
    },
    {
      "rule_name": "性别枚举校验",
      "rule_type": "enum",
      "column": "gender",
      "params": {"values": ["男", "女"]}
    },
    {
      "rule_name": "邮箱格式校验",
      "rule_type": "regex",
      "column": "email",
      "params": {"pattern": "^[\\w\\.-]+@[\\w\\.-]+\\.\\w+$"}
    }
  ]
}
```

## 质量评分规则

- 单条规则通过率：`(总行数 - 异常行数) / 总行数`（总行数为 0 时记 0）
- 整体质量评分：所有规则通过率的平均值 × 100（0-100 分）
- 质量等级：

| 等级 | 评分区间 |
| --- | --- |
| 优秀 | ≥ 95 |
| 良好 | ≥ 85 |
| 一般 | ≥ 70 |
| 较差 | < 70 |

## 快速开始

### 环境要求

- Python 3.10+
- 依赖见 [requirements.txt](requirements.txt)（pandas、numpy、openpyxl、streamlit、plotly、sqlalchemy、pytest）

### 安装依赖

```bash
# 运行依赖
pip install -r requirements.txt

# 开发 / 测试依赖（包含 pytest、ruff、black、mypy 等）
pip install -r requirements-dev.txt

# 也可以作为可编辑包安装（提供 quality-engine 命令）
pip install -e .
```

### 运行示例

```bash
# 1. 命令行演示（使用 sample_data/users.csv 与 configs/rules.json）
python -m quality_engine demo
# 安装为包后也可使用：quality-engine demo

# 2. 校验单个 CSV / Excel 文件并导出报告
python -m quality_engine validate --input sample_data/users.csv --output-dir reports --excel reports/quality_report.xlsx

# 3. 批量校验多个文件 / 数据库表
python -m quality_engine batch --tasks configs/batch_tasks.json --export-dir reports/batch

# 4. 运行测试
python -m pytest -q

# 5. 启动可视化页面
streamlit run streamlit_app.py
```

默认页面地址：`http://localhost:8501`

### Python API 示例

```python
import pandas as pd
from quality_engine import DataQualityRuleEngine, run_engine_by_config

df = pd.DataFrame({
    "user_id": ["U001", "U002", "U002", None],
    "age": [20, 35, 200, -3],
    "email": ["a@example.com", "b@example.com", "invalid_email", "d@example.com"],
})

# 方式一：链式添加规则
engine = DataQualityRuleEngine(df)
engine.add_rule("用户ID非空校验", "not_null", "user_id")
engine.add_rule("年龄范围校验", "range", "age", {"min": 0, "max": 120})
engine.add_rule(
    "邮箱格式校验",
    "regex",
    "email",
    {"pattern": r"^[\w\.-]+@[\w\.-]+\.\w+$"},
)
report = engine.execute()

print(report.to_dataframe())          # 规则汇总
print(report.get_all_invalid_rows())  # 异常明细
print(report.get_quality_score())     # 质量评分

# 方式二：按 JSON 配置执行
report = run_engine_by_config(df, "configs/rules.json")
report.export_excel("reports/report.xlsx")
```

### 批量任务配置示例

[configs/batch_tasks.json](configs/batch_tasks.json)：

```json
{
  "tasks": [
    {"name": "用户数据批次1", "path": "../sample_data/users.csv"},
    {
      "name": "数据库用户表",
      "db_url": "sqlite:///sample_data/demo.db",
      "table_name": "users"
    }
  ]
}
```

任务支持文件路径（`path`，可选 `sheet_name`）或数据库表（`db_url` + `table_name`），数据库连接串基于 SQLAlchemy，例如：

- SQLite：`sqlite:///path/to/demo.db`
- MySQL：`mysql+pymysql://user:password@host:3306/db`
- PostgreSQL：`postgresql+psycopg2://user:password@host:5432/db`

## 可视化页面

![规则管理页面](docs/screenshots/rule_management_tab.jpg)

Streamlit 页面包含两个页签：

- **数据校验**：选择示例数据或上传 CSV / Excel（支持多工作表选择），展示总数据量、异常数据量、异常记录数、质量评分、质量等级、质量洞察横幅、各规则通过率图、规则汇总表（进度条）、异常明细筛选与 CSV / Excel 报告下载
- **规则管理**：查看规则库、新增规则、编辑规则（改名、类型、字段、参数）、启用 / 停用、删除规则

> 规则管理会写回 `configs/rules.json`，适合本地或演示环境使用；在 Streamlit Community Cloud 等临时文件系统上重启后会丢失修改，详见下方部署说明。

## 批量执行与调度

`quality_engine.batch.run_batch` 支持一次性执行多个文件 / 数据库表校验任务，并可统一导出每个任务的规则汇总与异常明细 CSV。可配合 Windows 计划任务、cron 或 APScheduler 周期性调用，实现定时质量巡检。详见 [quality_engine/batch.py](quality_engine/batch.py)。

## 项目结构

```text
.
├── quality_engine/
│   ├── __init__.py         # 包导出
│   ├── __main__.py         # python -m quality_engine 入口
│   ├── rules.py            # Rule 规则定义、校验与判定
│   ├── engine.py           # DataQualityRuleEngine 规则引擎
│   ├── report.py           # RuleResult / QualityReport 与导出
│   ├── config_loader.py    # 规则配置加载与保存
│   ├── rule_store.py       # 规则库增删改查（JSON）
│   ├── batch.py            # 批量校验 CSV / Excel / 数据库表
│   └── main.py             # 命令行入口
├── configs/
│   ├── rules.json          # 示例规则配置
│   └── batch_tasks.json    # 示例批量任务
├── sample_data/
│   ├── users.csv           # 示例数据（文档示例）
│   └── users_part2.csv     # 批量示例数据
├── docs/screenshots/       # 页面截图
├── tests/                  # pytest 自动化测试
├── streamlit_app.py        # Streamlit 可视化页面
├── requirements.txt
├── pytest.ini
└── README.md
```

## 测试

```bash
python -m pytest -q
```

测试覆盖：规则类型与参数校验、引擎执行与汇总、质量评分、规则配置加载保存、规则库 CRUD、CSV / Excel / SQLite 批量校验、报告导出、Streamlit 页面渲染与规则管理交互流程。

## 部署

### 本地运行

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

### Streamlit Community Cloud

1. 将仓库推送到 GitHub
2. 在 Streamlit Community Cloud 新建应用，选择仓库与本项目 `streamlit_app.py`
3. 依赖会自动按 `requirements.txt` 安装

> 注意：云端文件系统为临时存储，页面上的规则管理写操作在应用重启 / 重新部署后会恢复为仓库中的 `configs/rules.json`。如需持久化规则，请扩展为数据库存储。

### Docker

项目提供 [Dockerfile](Dockerfile) 与 [.dockerignore](.dockerignore)：

```bash
docker build -t data-quality-rule-engine .
docker run --rm -p 8501:8501 data-quality-rule-engine
```

启动后访问 `http://localhost:8501`，容器内置健康检查 `/_stcore/health`。

### 持续集成

[.github/workflows/tests.yml](.github/workflows/tests.yml) 在 Python 3.10–3.13 矩阵上执行：

1. `ruff check .` 代码检查
2. `black --check .` 格式检查
3. `mypy quality_engine` 类型检查
4. `pytest --cov=quality_engine --cov-report=term-missing` 测试与覆盖率

## Roadmap

- [ ] 规则权重与严重级别
- [ ] 日期格式校验与跨字段校验
- [ ] SQLite 规则库与历史报告对比
- [ ] 大文件分块校验
- [ ] 更多数据库驱动与集成测试

## License

本项目基于 [MIT License](LICENSE) 开源。
