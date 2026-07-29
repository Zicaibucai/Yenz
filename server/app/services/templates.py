from datetime import datetime, timezone
from typing import Any, Dict


def _metadata(summary: str) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "created_at": now,
        "updated_at": now,
        "created_by": "demo@yenz.ai",
        "version": 1,
        "change_summary": summary,
    }


def blank_dsl(name: str, description: str = "") -> Dict[str, Any]:
    return {
        "schema_version": "1.0",
        "application": {
            "name": name,
            "description": description,
            "icon": "workflow",
            "status": "DRAFT",
            "app_type": "AI_WORKFLOW",
        },
        "workflow": {
            "entry": "start",
            "exits": ["end"],
            "nodes": [
                {
                    "id": "start",
                    "type": "START",
                    "name": "开始",
                    "position": {"x": 80, "y": 180},
                    "outputs": [{"name": "input", "data_type": "object"}],
                    "config": {},
                },
                {
                    "id": "end",
                    "type": "END",
                    "name": "结束",
                    "position": {"x": 460, "y": 180},
                    "inputs": [{"name": "result", "data_type": "any"}],
                    "config": {},
                },
            ],
            "edges": [{"id": "e-start-end", "source": "start", "target": "end"}],
        },
        "variables": [],
        "page_schema": {
            "title": name,
            "description": description,
            "layout": "single",
            "components": [
                {"id": "heading", "type": "Heading", "props": {"text": name, "level": 1}},
                {"id": "form", "type": "Form", "props": {"submitLabel": "开始运行"}},
                {
                    "id": "question",
                    "type": "TextArea",
                    "props": {"name": "question", "label": "输入"},
                },
                {"id": "status", "type": "RunStatus", "props": {}},
                {"id": "result", "type": "Markdown", "props": {"source": "$.result"}},
            ],
        },
        "permissions": {
            "run": ["ADMIN", "EDITOR", "VIEWER"],
            "edit": ["ADMIN", "EDITOR"],
            "approve": ["ADMIN", "EDITOR"],
        },
        "tests": [
            {
                "id": "smoke",
                "name": "基本运行",
                "input": {"question": "你好"},
                "assertions": [{"path": "$.result", "operator": "exists"}],
            }
        ],
        "metadata": _metadata("创建空白应用"),
    }


def data_quality_dsl(name: str = "项目数据质量巡检应用") -> Dict[str, Any]:
    nodes = [
        ("start", "START", "上传项目台账", 40, 220, {"input_schema": ["file_id", "fields"]}),
        ("parse_file", "FILE_PARSER", "解析 CSV / XLSX", 280, 220, {}),
        (
            "quality_check",
            "DATA_QUALITY",
            "检查数据质量",
            540,
            220,
            {"checks": ["missing", "duplicate", "type", "outlier"]},
        ),
        (
            "explain",
            "LLM",
            "生成问题解释与建议",
            800,
            220,
            {"model": "fast", "temperature": 0.2, "purpose": "data_quality"},
        ),
        ("report", "REPORT_GENERATOR", "生成数据质量报告", 1060, 220, {"format": "markdown"}),
        (
            "approval",
            "HUMAN_APPROVAL",
            "数据负责人审核",
            1320,
            220,
            {"reject_target": "report", "risk_summary": "报告批准后才允许导出"},
        ),
        (
            "notify",
            "NOTIFICATION",
            "发送站内通知",
            1580,
            220,
            {"message": "数据质量报告已批准，可下载"},
        ),
        ("end", "END", "允许导出报告", 1820, 220, {}),
    ]
    node_data = [
        {
            "id": node_id,
            "type": node_type,
            "name": node_name,
            "position": {"x": x, "y": y},
            "inputs": [] if node_type == "START" else [{"name": "state", "data_type": "object"}],
            "outputs": [] if node_type == "END" else [{"name": "state", "data_type": "object"}],
            "config": config,
            "retry": 1 if node_type in {"LLM", "FILE_PARSER"} else 0,
        }
        for node_id, node_type, node_name, x, y, config in nodes
    ]
    edges = [
        {"id": "e1", "source": "start", "target": "parse_file"},
        {"id": "e2", "source": "parse_file", "target": "quality_check"},
        {"id": "e3", "source": "quality_check", "target": "explain"},
        {"id": "e4", "source": "explain", "target": "report"},
        {"id": "e5", "source": "report", "target": "approval"},
        {
            "id": "e6",
            "source": "approval",
            "target": "notify",
            "condition": "approval == 'approved'",
            "label": "批准",
        },
        {
            "id": "e7",
            "source": "approval",
            "target": "report",
            "condition": "approval == 'rejected'",
            "label": "驳回修改",
        },
        {"id": "e8", "source": "notify", "target": "end"},
    ]
    return {
        "schema_version": "1.0",
        "application": {
            "name": name,
            "description": "上传脱敏项目台账，自动检查缺失、重复、类型和异常值，经负责人审批后导出报告。",
            "icon": "table-properties",
            "status": "DRAFT",
            "app_type": "DATA_APP",
        },
        "workflow": {"nodes": node_data, "edges": edges, "entry": "start", "exits": ["end"]},
        "variables": [
            {
                "name": "selected_fields",
                "data_type": "array",
                "default": [],
                "scope": "application",
            },
            {"name": "MAX_ROWS", "data_type": "number", "default": 10000, "scope": "environment"},
        ],
        "page_schema": {
            "title": name,
            "description": "上传 CSV 或 XLSX 项目台账，选择检查字段并生成可审阅的质量报告。",
            "layout": "two-column",
            "components": [
                {"id": "heading", "type": "Heading", "props": {"text": name, "level": 1}},
                {
                    "id": "notice",
                    "type": "Alert",
                    "props": {"tone": "info", "text": "示例文件不含真实企业信息"},
                },
                {"id": "form", "type": "Form", "props": {"submitLabel": "开始巡检"}},
                {
                    "id": "file",
                    "type": "FileUpload",
                    "props": {"name": "file_id", "label": "项目台账", "accept": ".csv,.xlsx"},
                },
                {
                    "id": "fields",
                    "type": "Select",
                    "props": {"name": "fields", "label": "检查字段", "multiple": True},
                },
                {"id": "status", "type": "RunStatus", "props": {}},
                {"id": "metrics", "type": "MetricCard", "props": {"source": "$.quality_summary"}},
                {"id": "table", "type": "Table", "props": {"source": "$.issues"}},
                {"id": "report", "type": "Markdown", "props": {"source": "$.report"}},
                {"id": "approval", "type": "ApprovalCard", "props": {}},
                {
                    "id": "download",
                    "type": "Button",
                    "props": {"action": "download_report", "label": "下载报告"},
                },
            ],
        },
        "permissions": {
            "run": ["ADMIN", "EDITOR", "VIEWER"],
            "edit": ["ADMIN", "EDITOR"],
            "approve": ["ADMIN", "EDITOR"],
        },
        "tests": [
            {
                "id": "dq-smoke",
                "name": "示例数据巡检",
                "input": {"sample": "project-ledger.csv", "fields": ["project_name", "budget"]},
                "assertions": [
                    {"path": "$.report", "operator": "exists"},
                    {"path": "$.quality_summary.total_rows", "operator": "gte", "expected": 1},
                ],
            }
        ],
        "metadata": _metadata("创建项目数据质量巡检模板"),
    }


def knowledge_qa_dsl(name: str, description: str = "") -> Dict[str, Any]:
    data = blank_dsl(name, description or "检索应用知识库并生成带来源脚注的回答。")
    data["workflow"] = {
        "entry": "start",
        "exits": ["end"],
        "nodes": [
            {
                "id": "start",
                "type": "START",
                "name": "输入问题",
                "position": {"x": 60, "y": 180},
                "outputs": [{"name": "question", "data_type": "string"}],
                "config": {},
            },
            {
                "id": "search",
                "type": "KNOWLEDGE_SEARCH",
                "name": "检索知识库",
                "position": {"x": 320, "y": 180},
                "inputs": [{"name": "question", "data_type": "string"}],
                "outputs": [
                    {"name": "knowledge_results", "data_type": "array"}
                ],
                "config": {
                    "knowledge": {
                        "split_strategy": "PARAGRAPH",
                        "chunk_size": 800,
                        "overlap": 100,
                        "top_k": 5,
                        "metadata_filters": {
                            "file_names": [],
                            "date_from": None,
                            "date_to": None,
                            "tags": [],
                        },
                    }
                },
            },
            {
                "id": "answer",
                "type": "LLM",
                "name": "依据引用生成回答",
                "position": {"x": 580, "y": 180},
                "inputs": [
                    {"name": "knowledge_results", "data_type": "array"}
                ],
                "outputs": [
                    {"name": "explanation", "data_type": "string"}
                ],
                "config": {"model": "fast", "purpose": "knowledge_qa"},
            },
            {
                "id": "report",
                "type": "REPORT_GENERATOR",
                "name": "生成带脚注报告",
                "position": {"x": 840, "y": 180},
                "inputs": [
                    {"name": "knowledge_results", "data_type": "array"}
                ],
                "outputs": [{"name": "report", "data_type": "string"}],
                "config": {
                    "format": "markdown",
                    "render_citations": True,
                },
            },
            {
                "id": "end",
                "type": "END",
                "name": "返回引用回答",
                "position": {"x": 1100, "y": 180},
                "inputs": [{"name": "report", "data_type": "string"}],
                "config": {},
            },
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "search"},
            {"id": "e2", "source": "search", "target": "answer"},
            {"id": "e3", "source": "answer", "target": "report"},
            {"id": "e4", "source": "report", "target": "end"},
        ],
    }
    data["metadata"] = _metadata("创建知识检索与引用报告应用")
    return data


def template_dsl(template: str | None, name: str, description: str = "") -> Dict[str, Any]:
    if template == "data-quality":
        return data_quality_dsl(name)
    if template in {"policy-qa", "knowledge-qa"}:
        return knowledge_qa_dsl(name, description)
    if template in {"weekly-report", "document-approval"}:
        data = blank_dsl(name, description)
        data["application"]["app_type"] = (
            "BUSINESS_PROCESS" if template == "document-approval" else "AI_WORKFLOW"
        )
        return data
    return blank_dsl(name, description)
