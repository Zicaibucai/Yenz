#!/usr/bin/env python3
"""Yenz DSL CI utility: normalize export, validate, and create structured diff reports."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from app.services.dsl_diff import normalized_json, structured_diff  # noqa: E402
from app.services.dsl_service import parse_and_validate  # noqa: E402


def _load(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"文件不存在: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败 {path}:{exc.lineno}:{exc.colno}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"DSL 顶层必须是对象: {path}")
    return raw


def _validate(raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    dsl, result = parse_and_validate(raw)
    payload = result.as_dict()
    if dsl:
        payload["schema_version"] = dsl.schema_version
        payload["node_count"] = len(dsl.workflow.nodes)
        payload["edge_count"] = len(dsl.workflow.edges)
    return payload, bool(dsl and result.valid)


def command_export(args: argparse.Namespace) -> int:
    raw = _load(args.input)
    validation, valid = _validate(raw)
    if not valid:
        print(json.dumps(validation, ensure_ascii=False, indent=2))
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(normalized_json(raw), encoding="utf-8")
    print(json.dumps({"valid": True, "output": str(args.output)}, ensure_ascii=False))
    return 0


def command_validate(args: argparse.Namespace) -> int:
    validation, valid = _validate(_load(args.input))
    print(json.dumps(validation, ensure_ascii=False, indent=2))
    return 0 if valid else 1


def command_diff(args: argparse.Namespace) -> int:
    before = _load(args.before)
    after = _load(args.after)
    before_validation, before_valid = _validate(before)
    after_validation, after_valid = _validate(after)
    report = {
        "valid": before_valid and after_valid,
        "before_validation": before_validation,
        "after_validation": after_validation,
        "diff": structured_diff(before, after) if before_valid and after_valid else None,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if report["valid"] else 1


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description="Yenz Studio DSL CI：规范化导出、语义校验和结构化差异报告"
    )
    commands = cli.add_subparsers(dest="command", required=True)

    export = commands.add_parser("export", help="校验并导出规范化 JSON")
    export.add_argument("input", type=Path)
    export.add_argument("output", type=Path)
    export.set_defaults(handler=command_export)

    validate = commands.add_parser("validate", help="执行 Schema 与语义校验")
    validate.add_argument("input", type=Path)
    validate.set_defaults(handler=command_validate)

    diff = commands.add_parser("diff", help="校验两个 DSL 并生成节点/边结构化差异")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    diff.add_argument("--output", "-o", type=Path)
    diff.set_defaults(handler=command_diff)
    return cli


def main() -> int:
    args = parser().parse_args()
    try:
        return int(args.handler(args))
    except ValueError as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
