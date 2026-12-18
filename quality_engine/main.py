"""命令行入口：支持 demo / validate / batch 三个子命令。

运行示例：
    python -m quality_engine demo
    python -m quality_engine validate --input sample_data/users.csv --export-excel reports/report.xlsx
    python -m quality_engine batch --tasks configs/batch_tasks.json --export-dir reports
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .batch import batch_results_to_dataframe, read_data_file, run_batch, validate_file
from .config_loader import run_engine_by_config
from .report import QualityReport

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "rules.json"
DEFAULT_SAMPLE_PATH = PROJECT_ROOT / "sample_data" / "users.csv"


def print_report(report: QualityReport, title: str = "数据质量校验结果") -> None:
    print(f"========== {title} ==========")
    print(f"总数据量: {report.total_rows}")
    print(f"异常数据量(去重行): {report.invalid_row_count}")
    print(f"异常记录数(规则x行): {report.total_invalid_records}")
    print(f"质量评分: {report.get_quality_score():.2f} ({report.get_quality_level()})")
    print("\n---------- 规则校验汇总 ----------")
    print(report.to_dataframe().to_string(index=False))
    invalid_df = report.get_all_invalid_rows()
    print("\n---------- 异常数据明细 ----------")
    if invalid_df.empty:
        print("未发现异常数据")
    else:
        print(invalid_df.to_string(index=False))


def cmd_demo(args: argparse.Namespace) -> int:
    config_path = Path(args.config) if args.config else DEFAULT_CONFIG_PATH
    data_path = Path(args.input) if args.input else DEFAULT_SAMPLE_PATH
    try:
        df = read_data_file(data_path)
        report = run_engine_by_config(df, config_path)
    except Exception as exc:
        print(f"演示校验失败: {exc}", file=sys.stderr)
        return 1
    print_report(report, "数据质量校验汇总（示例）")
    if args.excel:
        exported = report.export_excel(args.excel)
        print(f"\nExcel 报告已导出: {exported}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    sheet_name = args.sheet if args.sheet is not None else 0
    try:
        report = validate_file(args.input, args.config, sheet_name=sheet_name)
    except Exception as exc:
        print(f"校验失败: {exc}", file=sys.stderr)
        return 1
    print_report(report, f"数据质量校验结果 - {Path(args.input).name}")
    if args.output_dir:
        output_dir = Path(args.output_dir)
        stem = Path(args.input).stem
        summary_path = report.export_summary(output_dir / f"{stem}_规则汇总.csv")
        detail_path = report.export_invalid_rows(output_dir / f"{stem}_异常明细.csv")
        print(f"\n规则汇总已导出: {summary_path}")
        print(f"异常明细已导出: {detail_path}")
    if args.excel:
        exported = report.export_excel(args.excel)
        print(f"Excel 报告已导出: {exported}")
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    try:
        results = run_batch(args.tasks, args.config, export_dir=args.export_dir)
    except Exception as exc:
        print(f"批量校验失败: {exc}", file=sys.stderr)
        return 1
    summary_df = batch_results_to_dataframe(results)
    print("========== 批量校验结果汇总 ==========")
    print(summary_df.drop(columns=["summary_path", "detail_path"]).to_string(index=False))
    if args.export_dir:
        print(f"\n各任务报告已导出到目录: {args.export_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m quality_engine",
        description="数据质量校验规则引擎命令行工具",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser("demo", help="运行示例数据的校验演示")
    demo_parser.add_argument("--input", help="数据文件路径，默认 sample_data/users.csv")
    demo_parser.add_argument("--config", help="规则配置 JSON 路径，默认 configs/rules.json")
    demo_parser.add_argument("--excel", help="将校验报告导出为 Excel 文件路径")
    demo_parser.set_defaults(func=cmd_demo)

    validate_parser = subparsers.add_parser("validate", help="对单个 CSV / Excel 文件执行校验")
    validate_parser.add_argument("--input", required=True, help="待校验数据文件路径")
    validate_parser.add_argument(
        "--config", default=str(DEFAULT_CONFIG_PATH), help="规则配置 JSON 路径"
    )
    validate_parser.add_argument("--sheet", help="Excel 工作表名称，默认第一个工作表")
    validate_parser.add_argument("--output-dir", help="导出规则汇总与异常明细 CSV 的目录")
    validate_parser.add_argument("--excel", help="导出包含汇总与明细的 Excel 报告路径")
    validate_parser.set_defaults(func=cmd_validate)

    batch_parser = subparsers.add_parser("batch", help="批量校验多个 CSV / Excel / 数据库表")
    batch_parser.add_argument("--tasks", required=True, help="批量任务 JSON 文件路径")
    batch_parser.add_argument(
        "--config", default=str(DEFAULT_CONFIG_PATH), help="规则配置 JSON 路径"
    )
    batch_parser.add_argument("--export-dir", help="各任务报告导出目录")
    batch_parser.set_defaults(func=cmd_batch)

    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
