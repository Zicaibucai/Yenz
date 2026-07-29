from __future__ import annotations

import asyncio
import io
import zipfile

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, StreamObject
from sqlalchemy import select

from app.api.routers import modeling
from app.database import SessionLocal
from app.domain.modeling import EntityExtraction, ExtractedEntity
from app.models import DocumentModelingSession, Project, User
from app.services.document_modeling import extract_entities, parse_document
from app.services.model_provider import ModelProvider, ProviderError

POLICY_TEXT = """采购管理办法

业务部门提出采购申请，明确采购需求和采购预算。

采购部门会同财务部门开展需求审查和预算审核。

采购方式经审批后，由采购中心组织实施招标采购并选择供应商。

采购完成后由验收人员组织验收，财务部门办理付款并备案归档。
"""


def test_unfinished_sessions_can_be_listed_and_reopened(
    client,
    auth_headers,
) -> None:
    with SessionLocal() as db:
        project = db.scalar(select(Project))
        user = db.scalar(select(User).where(User.email == "demo@yenz.ai"))
        assert project and user
        segments = parse_document(POLICY_TEXT.encode(), "recoverable-policy.txt")
        item = DocumentModelingSession(
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=user.id,
            application_name="可恢复采购草稿",
            domain="procurement",
            document_name="recoverable-policy.txt",
            content_type="text/plain",
            storage_path="test",
            document_sha256="d" * 64,
            segments=[segment.model_dump(mode="json") for segment in segments],
            status="ENTITY_FAILED",
            last_error={
                "pass": "entities",
                "category": "request_cancelled",
                "message": "页面连接已中断",
                "source_segment": None,
                "retryable": True,
            },
        )
        db.add(item)
        db.commit()
        session_id = item.id
        project_id = project.id

    listed = client.get(
        f"/api/apps/modeling/sessions?project_id={project_id}",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert session_id in {session["id"] for session in listed.json()}

    reopened = client.get(
        f"/api/apps/modeling/sessions/{session_id}",
        headers=auth_headers,
    )
    assert reopened.status_code == 200
    assert reopened.json()["last_error"]["retryable"] is True


def test_document_modeling_three_pass_confirmation_creates_first_version_only_at_end(
    client, auth_headers
) -> None:
    import pytest

    from tests.conftest import has_live_model_key

    if not has_live_model_key():
        pytest.skip("文档建模三趟需要真实模型密钥")
    project_id = client.get("/api/projects", headers=auth_headers).json()[0]["id"]
    before_ids = {item["id"] for item in client.get("/api/apps", headers=auth_headers).json()}
    created = client.post(
        "/api/apps/modeling/sessions",
        headers=auth_headers,
        data={
            "project_id": project_id,
            "application_name": "公开制度采购流程",
            "domain": "procurement",
        },
        files={
            "upload": (
                "公开采购管理办法.txt",
                POLICY_TEXT.encode(),
                "text/plain",
            )
        },
    )
    assert created.status_code == 201
    session = created.json()
    assert session["status"] == "ENTITIES_READY"
    assert session["application_id"] is None
    assert session["entities"]["items"]
    assert all(
        item["source"]["document_name"] == "公开采购管理办法.txt"
        and len(item["source"]["excerpt"]) <= 200
        for item in session["entities"]["items"]
    )
    assert {
        item["id"] for item in client.get("/api/apps", headers=auth_headers).json()
    } == before_ids

    entities = client.post(
        f"/api/apps/modeling/sessions/{session['id']}/entities/confirm",
        headers=auth_headers,
        json={"selected_entity_ids": [item["id"] for item in session["entities"]["items"]]},
    )
    assert entities.status_code == 200
    session = entities.json()
    assert session["status"] == "RELATIONSHIPS_READY", session["last_error"]
    assert len(session["relationships"]["steps"]) >= 5

    relations = client.post(
        f"/api/apps/modeling/sessions/{session['id']}/relationships/confirm",
        headers=auth_headers,
        json={
            "selected_step_ids": [item["id"] for item in session["relationships"]["steps"]],
            "selected_relation_ids": [item["id"] for item in session["relationships"]["relations"]],
        },
    )
    assert relations.status_code == 200
    session = relations.json()
    assert session["status"] == "PATCH_READY", session["last_error"]
    assert session["validation"]["valid"]
    assert all(
        item["selected_default"] is (item["confidence"] != "low") for item in session["patch_items"]
    )
    for operation in session["patch"]["operations"]:
        if operation["op"] == "add_node":
            assert operation["node"]["source"]
            assert operation["node"]["confidence"] in {"high", "low"}
        if operation["op"] == "add_edge":
            assert operation["edge"]["source_ref"]
            assert operation["edge"]["confidence"] in {"high", "low"}

    assert {
        item["id"] for item in client.get("/api/apps", headers=auth_headers).json()
    } == before_ids

    confirmed = client.post(
        f"/api/apps/modeling/sessions/{session['id']}/confirm",
        headers=auth_headers,
        json={"selected_item_ids": [item["id"] for item in session["patch_items"]]},
    )
    assert confirmed.status_code == 200
    application = confirmed.json()["application"]
    dsl = client.get(f"/api/apps/{application['id']}/dsl", headers=auth_headers).json()
    assert dsl["application"]["app_type"] == "BUSINESS_PROCESS"
    assert all(node["source"] for node in dsl["workflow"]["nodes"])
    assert all(edge["source_ref"] for edge in dsl["workflow"]["edges"])
    versions = client.get(f"/api/apps/{application['id']}/versions", headers=auth_headers).json()
    assert len(versions) == 1
    assert versions[0]["change_summary"] == session["patch"]["summary"]
    assert versions[0]["change_summary"].strip()


def test_failed_pass_keeps_application_repository_clean_and_can_retry(
    client, auth_headers, monkeypatch
) -> None:
    project_id = client.get("/api/projects", headers=auth_headers).json()[0]["id"]
    before_ids = {item["id"] for item in client.get("/api/apps", headers=auth_headers).json()}
    original = modeling.extract_entities

    async def fail_once(*_args, **_kwargs):
        raise ProviderError("模型返回的角色列表不是合法 JSON", "invalid_output")

    monkeypatch.setattr(modeling, "extract_entities", fail_once)
    response = client.post(
        "/api/apps/modeling/sessions",
        headers=auth_headers,
        data={
            "project_id": project_id,
            "application_name": "失败隔离",
            "domain": "procurement",
        },
        files={"upload": ("policy.md", POLICY_TEXT.encode(), "text/markdown")},
    )
    assert response.status_code == 201
    session = response.json()
    assert session["status"] == "ENTITY_FAILED"
    assert session["last_error"]["retryable"]
    assert "角色列表" in session["last_error"]["message"]
    assert session["last_error"]["source_segment"]["text"].startswith("采购管理办法")
    unfinished = client.get(
        f"/api/apps/modeling/sessions?project_id={project_id}",
        headers=auth_headers,
    )
    assert unfinished.status_code == 200
    assert session["id"] in {item["id"] for item in unfinished.json()}
    assert {
        item["id"] for item in client.get("/api/apps", headers=auth_headers).json()
    } == before_ids

    monkeypatch.setattr(modeling, "extract_entities", original)
    from tests.conftest import has_live_model_key

    if not has_live_model_key():
        import pytest

        pytest.skip("重试成功路径需要真实模型密钥")
    retried = client.post(
        f"/api/apps/modeling/sessions/{session['id']}/retry",
        headers=auth_headers,
        json={},
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "ENTITIES_READY"


def test_txt_docx_and_pdf_parsers_preserve_paragraph_or_page_evidence() -> None:
    txt = parse_document("第一段\n\n第二段".encode(), "policy.md")
    assert [item.paragraph for item in txt] == [1, 2]

    document_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body><w:p><w:r><w:t>DOCX procurement approval</w:t></w:r></w:p></w:body>
    </w:document>"""
    docx_buffer = io.BytesIO()
    with zipfile.ZipFile(docx_buffer, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
    docx = parse_document(docx_buffer.getvalue(), "policy.docx")
    assert docx[0].text == "DOCX procurement approval"

    pdf_buffer = io.BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    stream = StreamObject()
    stream._data = b"BT /F1 12 Tf 72 720 Td (Procurement approval policy) Tj ET"
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(pdf_buffer)
    pdf = parse_document(pdf_buffer.getvalue(), "policy.pdf")
    assert pdf[0].page == 1
    assert "Procurement approval policy" in pdf[0].text

    with pytest.raises(ValueError, match="仅支持"):
        parse_document(b"unsupported", "policy.rtf")


class HallucinatingProvider(ModelProvider):
    async def chat(self, messages, *, fast=False):
        return ""

    async def structured_output(self, messages, schema, *, fast=False):
        return EntityExtraction(
            domain="procurement",
            items=[
                ExtractedEntity(
                    id="role_1",
                    category="role",
                    name="法务部",
                    value="法务部",
                    confidence="high",
                    source={
                        "document_name": "policy.txt",
                        "page": None,
                        "paragraph": 1,
                        "excerpt": "原文并不存在的法务审批",
                    },
                )
            ],
        )

    async def stream(self, messages, *, fast=False):
        if False:
            yield ""

    async def test_connection(self):
        return {"success": True}


@pytest.mark.asyncio
async def test_hallucinated_evidence_is_rejected_before_next_pass() -> None:
    segments = parse_document(POLICY_TEXT.encode(), "policy.txt")
    with pytest.raises(ValueError, match="无法在第 1 段定位"):
        await extract_entities(
            HallucinatingProvider(),
            "policy.txt",
            "procurement",
            segments,
        )


@pytest.mark.asyncio
async def test_cancelled_browser_request_preserves_session_as_retryable(
    monkeypatch,
) -> None:
    with SessionLocal() as db:
        project = db.scalar(select(Project))
        user = db.scalar(select(User).where(User.email == "demo@yenz.ai"))
        assert project and user
        segments = parse_document(POLICY_TEXT.encode(), "cancelled-policy.txt")
        item = DocumentModelingSession(
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=user.id,
            application_name="连接中断恢复",
            domain="procurement",
            document_name="cancelled-policy.txt",
            content_type="text/plain",
            storage_path="test",
            document_sha256="b" * 64,
            segments=[segment.model_dump(mode="json") for segment in segments],
            status="UPLOADED",
        )
        db.add(item)
        db.commit()
        session_id = item.id

        async def cancel_extraction(*_args, **_kwargs):
            raise asyncio.CancelledError

        monkeypatch.setattr(modeling, "extract_entities", cancel_extraction)
        monkeypatch.setattr(
            modeling,
            "get_workspace_model_provider",
            lambda *_args, **_kwargs: HallucinatingProvider(),
        )
        with pytest.raises(asyncio.CancelledError):
            await modeling._run_entities(db, item, project.workspace_id)

        db.expire_all()
        recovered = db.get(DocumentModelingSession, session_id)
        assert recovered
        assert recovered.status == "ENTITY_FAILED"
        assert recovered.last_error["category"] == "request_cancelled"
        assert recovered.last_error["retryable"] is True
