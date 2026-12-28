#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF 表格归一化结果的最小质检脚本。
只依赖 Python 标准库，适合在入库前批量检查 JSON。

用法：
    python validate_table_rows.py table_rows.example.json
不传文件时，默认检查脚本同目录下的 table_rows.example.json。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REQUIRED_TOP_FIELDS = [
    "table_id",
    "doc_title",
    "page_start",
    "page_end",
    "title",
    "header_paths",
    "rows",
]

REQUIRED_CELL_FIELDS = ["供应商类别", "款项类型", "付款比例"]
PLACEHOLDER_VALUES = {"", "none", "null", "todo", "待补充", "同上", "合并单元格"}
PERCENT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")
FOOTNOTE_MARK_RE = re.compile(r"[*†‡§]")


def add_error(errors: list[str], table_id: str, row_id: str | None, message: str) -> None:
    location = f"{table_id}/{row_id}" if row_id else table_id
    errors.append(f"[{location}] {message}")


def validate_table(data: dict) -> list[str]:
    errors: list[str] = []
    table_id = str(data.get("table_id", "unknown-table"))

    for field in REQUIRED_TOP_FIELDS:
        if field not in data or data[field] in (None, "", []):
            add_error(errors, table_id, None, f"缺少顶层字段或字段为空：{field}")

    if errors:
        return errors

    headers = data["header_paths"]
    if len(headers) != len(set(headers)):
        add_error(errors, table_id, None, "header_paths 存在重复列名，多级表头可能没有展开成唯一路径")

    page_start = data["page_start"]
    page_end = data["page_end"]
    if not (isinstance(page_start, int) and isinstance(page_end, int) and page_start <= page_end):
        add_error(errors, table_id, None, "page_start/page_end 必须是整数，且 page_start <= page_end")

    footnotes = data.get("footnotes", [])
    footnote_markers = {str(item.get("marker", "")) for item in footnotes if item.get("marker")}
    rows = data["rows"]
    seen_row_ids: set[str] = set()
    data_row_count = 0

    if page_end > page_start:
        warnings = " ".join(data.get("warnings", []))
        if "continued_table_merged" not in warnings:
            add_error(
                errors,
                table_id,
                None,
                "表格跨页但 warnings 未记录 continued_table_merged；请确认是否做过续表合并和重复表头清理",
            )

    for index, row in enumerate(rows, start=1):
        row_id = str(row.get("row_id") or f"第{index}行")
        row_type = row.get("row_type", "data")

        if row_id in seen_row_ids:
            add_error(errors, table_id, row_id, "row_id 重复")
        seen_row_ids.add(row_id)

        page = row.get("page")
        if not isinstance(page, int) or not (page_start <= page <= page_end):
            add_error(errors, table_id, row_id, f"page={page!r} 不在表格页码范围内")

        if row_type != "data":
            continue

        data_row_count += 1
        cells = row.get("cells")
        if not isinstance(cells, dict):
            add_error(errors, table_id, row_id, "cells 必须是对象")
            continue

        missing_columns = [h for h in headers if h not in cells]
        if missing_columns:
            add_error(errors, table_id, row_id, f"cells 缺少表头列：{missing_columns}")

        extra_columns = [c for c in cells if c not in headers]
        if extra_columns:
            add_error(errors, table_id, row_id, f"cells 出现 header_paths 之外的列：{extra_columns}")

        for field in REQUIRED_CELL_FIELDS:
            value = str(cells.get(field, "")).strip()
            if value.lower() in PLACEHOLDER_VALUES:
                add_error(errors, table_id, row_id, f"必填字段 {field} 为空、占位或未向下填充：{value!r}")

        ratio = str(cells.get("付款比例", ""))
        match = PERCENT_RE.match(ratio)
        if not match:
            add_error(errors, table_id, row_id, f"付款比例不是百分比格式：{ratio!r}")
        else:
            number = float(match.group(1))
            if not 0 <= number <= 100:
                add_error(errors, table_id, row_id, f"付款比例超出 0-100%：{ratio}")

        text = str(row.get("text", ""))
        if not text:
            add_error(errors, table_id, row_id, "缺少可检索的自解释 text")
        else:
            if data["doc_title"] not in text or data["title"] not in text:
                add_error(errors, table_id, row_id, "text 未同时包含文档名和表标题，检索命中后可能找不到出处")
            if f"第{page}页" not in text:
                add_error(errors, table_id, row_id, "text 未包含当前页码")

            for header, value in cells.items():
                if value and str(value) not in text:
                    add_error(errors, table_id, row_id, f"text 未保留单元格值：{header}={value}")

        cell_blob = " ".join(str(v) for v in cells.values())
        used_marks = set(FOOTNOTE_MARK_RE.findall(cell_blob))
        missing_marks = used_marks - footnote_markers
        if missing_marks:
            add_error(errors, table_id, row_id, f"单元格使用了脚注标记 {sorted(missing_marks)}，但表级 footnotes 没有对应解释")

        declared_marks = set(row.get("footnote_markers", []))
        if used_marks and not declared_marks:
            add_error(errors, table_id, row_id, "单元格含脚注标记，但 row.footnote_markers 未声明")

        filled_fields = row.get("filled_fields", [])
        if not isinstance(filled_fields, list):
            add_error(errors, table_id, row_id, "filled_fields 必须是数组")
        else:
            for field in filled_fields:
                if field not in cells:
                    add_error(errors, table_id, row_id, f"filled_fields 记录了不存在的列：{field}")

    if data_row_count == 0:
        add_error(errors, table_id, None, "没有 row_type=data 的数据行")

    return errors


def main() -> int:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1]).expanduser().resolve()
    else:
        script_dir = Path(__file__).resolve().parent
        for name in ("table_rows.example.json", "附-table_rows.example.json"):
            candidate = script_dir / name
            if candidate.exists():
                path = candidate
                break
        else:
            path = script_dir / "table_rows.example.json"

    if not path.exists():
        print(f"文件不存在：{path}")
        return 2

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"JSON 解析失败：{exc}")
        return 2

    tables = data if isinstance(data, list) else [data]
    all_errors: list[str] = []
    for table in tables:
        all_errors.extend(validate_table(table))

    if all_errors:
        print(f"质检未通过，共 {len(all_errors)} 个问题：")
        for error in all_errors:
            print(" -", error)
        return 1

    row_count = sum(len(t.get("rows", [])) for t in tables)
    print(f"质检通过：{len(tables)} 张表、{row_count} 行。结构、页码、百分比、出处和脚注关联均正常。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
