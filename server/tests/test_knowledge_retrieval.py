from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient

from app.services.knowledge import split_content


def _create_knowledge_app(
    client: TestClient, headers: dict[str, str]
) -> dict:
    project = client.get("/api/projects", headers=headers).json()[0]
    response = client.post(
        "/api/apps",
        headers=headers,
        json={
            "project_id": project["id"],
            "name": f"知识治理 {uuid.uuid4().hex[:8]}",
            "template": "policy-qa",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _upload(
    client: TestClient,
    headers: dict[str, str],
    app_id: str,
    *,
    name: str,
    content: str,
    tags: str,
    source_date: str,
    strategy: str = "MARKDOWN_HEADING",
) -> dict:
    response = client.post(
        f"/api/apps/{app_id}/knowledge/documents",
        headers=headers,
        data={
            "tags": tags,
            "source_date": source_date,
            "split_strategy": strategy,
            "chunk_size": "200",
            "overlap": "20",
        },
        files={"upload": (name, content.encode("utf-8"), "text/markdown")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_three_split_strategies_are_deterministic() -> None:
    paragraphs = split_content(
        "第一段采购要求。\n\n第二段审批要求。\n\n第三段归档要求。",
        "PARAGRAPH",
        200,
        20,
    )
    assert [item["ordinal"] for item in paragraphs] == [0, 1, 2]
    assert paragraphs[1]["content"] == "第二段审批要求。"

    fixed = split_content("A" * 260, "FIXED", 100, 20)
    assert [len(item["content"]) for item in fixed] == [100, 100, 100]
    assert fixed[0]["content"][-20:] == fixed[1]["content"][:20]

    markdown = split_content(
        "# 采购管理\n超过100万元需财务总监审批。\n"
        "## 归档\n采购合同保存十年。\n"
        "# 报销管理\n发票必须真实完整。",
        "MARKDOWN_HEADING",
        200,
        20,
    )
    assert markdown[0]["heading_path"] == ["采购管理"]
    assert markdown[1]["heading_path"] == ["采购管理", "归档"]
    assert markdown[2]["heading_path"] == ["报销管理"]


def test_document_management_rechunk_and_metadata_filtered_search(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_knowledge_app(client, auth_headers)
    app_id = application["id"]
    procurement = _upload(
        client,
        auth_headers,
        app_id,
        name="采购制度.md",
        content=(
            "# 审批权限\n超过100万元的采购项目由财务总监审批。\n"
            "# 归档要求\n采购合同和验收单应保存十年。"
        ),
        tags="采购,制度",
        source_date="2025-01-10",
    )
    _upload(
        client,
        auth_headers,
        app_id,
        name="报销制度.md",
        content="# 报销要求\n差旅报销必须提供真实完整发票。",
        tags="报销,制度",
        source_date="2024-01-10",
    )

    listed = client.get(
        f"/api/apps/{app_id}/knowledge/documents", headers=auth_headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 2
    assert procurement["chunk_count"] == 2

    search = client.post(
        f"/api/apps/{app_id}/knowledge/search",
        headers=auth_headers,
        json={
            "question": "超过100万元采购由谁审批",
            "top_k": 5,
            "filters": {
                "file_names": ["采购制度.md"],
                "tags": ["采购"],
                "date_from": "2025-01-01",
                "date_to": "2025-12-31",
            },
        },
    )
    assert search.status_code == 200, search.text
    assert search.json()["retrieval_mode"] == "TERM"
    results = search.json()["results"]
    assert results
    assert all(item["document_name"] == "采购制度.md" for item in results)
    assert results[0]["heading_path"] == ["审批权限"]
    assert results[0]["score"] > 0
    assert results[0]["citation"]["label"] == "[1]"

    rechunked = client.post(
        f"/api/apps/{app_id}/knowledge/documents/{procurement['id']}/rechunk",
        headers=auth_headers,
        json={
            "split_strategy": "FIXED",
            "chunk_size": 100,
            "overlap": 20,
        },
    )
    assert rechunked.status_code == 200, rechunked.text
    assert rechunked.json()["split_strategy"] == "FIXED"
    assert rechunked.json()["chunk_count"] >= 1


def test_runtime_returns_citations_and_report_generator_footnotes(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_knowledge_app(client, auth_headers)
    _upload(
        client,
        auth_headers,
        application["id"],
        name="采购审批办法.md",
        content="# 金额权限\n超过100万元采购必须增加财务总监审批。",
        tags="采购",
        source_date="2026-01-01",
    )
    response = client.post(
        f"/api/apps/{application['id']}/runs",
        headers=auth_headers,
        json={
            "input": {"question": "超过100万元采购需要谁审批"},
            "mode": "TEST",
        },
    )
    assert response.status_code == 201, response.text
    run_id = response.json()["id"]
    for _ in range(80):
        run = client.get(f"/api/runs/{run_id}", headers=auth_headers).json()
        if run["status"] in {"SUCCEEDED", "FAILED"}:
            break
        time.sleep(0.025)
    assert run["status"] == "SUCCEEDED", run
    report = run["output_data"]["result"]
    assert "# 知识检索报告" in report
    assert "[^1]" in report
    assert "采购审批办法.md" in report
    node_search = next(
        item for item in run["node_runs"] if item["node_id"] == "search"
    )
    assert node_search["output"]["data"]["knowledge_results"][0]["citation"][
        "document_name"
    ] == "采购审批办法.md"


def test_frozen_snapshot_remains_searchable_after_live_document_is_deleted(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_knowledge_app(client, auth_headers)
    document = _upload(
        client,
        auth_headers,
        application["id"],
        name="冻结制度.md",
        content="# 冻结条款\n生产发布后必须使用冻结知识快照保证结果可复现。",
        tags="冻结",
        source_date="2026-02-01",
    )
    environments = client.get(
        f"/api/apps/{application['id']}/environments", headers=auth_headers
    ).json()
    dev = next(item for item in environments if item["name"] == "dev")
    deployed = client.post(
        f"/api/apps/{application['id']}/environments/{dev['id']}/deploy",
        headers=auth_headers,
        json={
            "version_id": application["current_version_id"],
            "access_type": "PUBLIC",
            "freeze_knowledge": True,
        },
    )
    assert deployed.status_code == 200, deployed.text
    snapshot_id = deployed.json()["deployment"]["knowledge_snapshot_id"]
    assert snapshot_id

    deleted = client.delete(
        f"/api/apps/{application['id']}/knowledge/documents/{document['id']}",
        headers=auth_headers,
    )
    assert deleted.status_code == 204
    live = client.post(
        f"/api/apps/{application['id']}/knowledge/search",
        headers=auth_headers,
        json={"question": "如何保证知识结果可复现"},
    )
    assert live.status_code == 200
    assert live.json()["results"] == []

    frozen = client.post(
        f"/api/apps/{application['id']}/knowledge/search",
        headers=auth_headers,
        json={
            "question": "如何保证知识结果可复现",
            "snapshot_id": snapshot_id,
        },
    )
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["results"][0]["document_name"] == "冻结制度.md"

    public_run = client.post(
        f"/api/public/apps/{dev['slug']}/runs",
        json={"input": {"question": "如何保证知识结果可复现"}},
    )
    assert public_run.status_code == 200, public_run.text
    assert public_run.json()["knowledge_snapshot_id"] == snapshot_id


def test_semantic_search_falls_back_honestly_without_embedding_config(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    """Without EMBEDDING_* config the API must report TERM mode, never pretend."""
    from app.services.model_provider import embedding_configured

    assert embedding_configured() is False
    application = _create_knowledge_app(client, auth_headers)
    app_id = application["id"]
    _upload(
        client,
        auth_headers,
        app_id,
        name="财务制度.md",
        content="# 审批\n报销超过五千元由财务经理审批。",
        tags="财务",
        source_date="2025-02-01",
    )
    search = client.post(
        f"/api/apps/{app_id}/knowledge/search",
        headers=auth_headers,
        json={"question": "报销审批人是谁", "top_k": 3, "filters": {}},
    )
    assert search.status_code == 200, search.text
    assert search.json()["retrieval_mode"] == "TERM"
    assert search.json()["results"]


def test_semantic_search_ranks_by_cosine_similarity(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    """With a scripted embedding endpoint, retrieval switches to SEMANTIC mode."""
    import app.services.model_provider as model_provider
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "embedding_base_url", "http://scripted.local/v1")
    monkeypatch.setattr(settings, "embedding_model", "scripted-embedding")

    async def scripted_embed(texts, settings=None):  # noqa: ARG001
        # Query "报销" aligns with the second chunk by construction.
        vectors = []
        for text in texts:
            if "报销" in text:
                vectors.append([1.0, 0.0])
            else:
                vectors.append([0.0, 1.0])
        return vectors

    monkeypatch.setattr(model_provider, "embed_texts", scripted_embed)
    import app.services.knowledge as knowledge_service

    monkeypatch.setattr(knowledge_service, "embed_texts", scripted_embed, raising=False)

    application = _create_knowledge_app(client, auth_headers)
    app_id = application["id"]
    _upload(
        client,
        auth_headers,
        app_id,
        name="制度汇编.md",
        content="# 采购\n采购需要三方比价。\n# 报销\n报销需要完整发票。",
        tags="制度",
        source_date="2025-03-01",
    )
    search = client.post(
        f"/api/apps/{app_id}/knowledge/search",
        headers=auth_headers,
        json={"question": "报销发票要求", "top_k": 2, "filters": {}},
    )
    assert search.status_code == 200, search.text
    assert search.json()["retrieval_mode"] == "SEMANTIC"
    results = search.json()["results"]
    assert results
    assert "报销" in results[0]["content"]
    assert results[0]["retrieval_mode"] == "SEMANTIC"
