from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.models import AuditLog, Deployment, Environment, Run
from app.services.model_provider import DeepSeekProvider, get_environment_model_provider


def _create_app(client: TestClient, headers: dict[str, str]) -> dict:
    project = client.get("/api/projects", headers=headers).json()[0]
    response = client.post(
        "/api/apps",
        headers=headers,
        json={
            "project_id": project["id"],
            "name": f"环境治理 {uuid.uuid4().hex[:8]}",
            "template": "blank",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _environment_map(client: TestClient, headers: dict[str, str], app_id: str) -> dict[str, dict]:
    response = client.get(f"/api/apps/{app_id}/environments", headers=headers)
    assert response.status_code == 200, response.text
    return {item["name"]: item for item in response.json()}


def _approve(client: TestClient, headers: dict[str, str], app_id: str, deployment_id: str) -> dict:
    response = client.post(
        f"/api/apps/{app_id}/deployments/{deployment_id}/approve",
        headers=headers,
        json={"comment": "集成测试审批"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_default_environments_dev_direct_and_environment_public_path(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    environments = _environment_map(client, auth_headers, application["id"])

    assert list(environments) == ["dev", "staging", "prod"]
    assert environments["dev"]["model_provider_mode"] == "WORKSPACE"
    assert environments["staging"]["model_provider_mode"] == "WORKSPACE"
    assert environments["prod"]["model_provider_mode"] == "WORKSPACE"
    assert all(f"-{name}" in environments[name]["slug"] for name in environments)
    assert all(item["current_version_id"] is None for item in environments.values())

    configured = client.patch(
        f"/api/apps/{application['id']}/environments/{environments['dev']['id']}",
        headers=auth_headers,
        json={
            "access_type": "PUBLIC",
            "model_provider_mode": "WORKSPACE",
            "variables": {"tenant": "dev-governed", "threshold": 100},
        },
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["variables"]["tenant"] == "dev-governed"

    deployed = client.post(
        f"/api/apps/{application['id']}/environments/{environments['dev']['id']}/deploy",
        headers=auth_headers,
        json={
            "version_id": application["current_version_id"],
            "access_type": "PUBLIC",
        },
    )
    assert deployed.status_code == 200, deployed.text
    assert deployed.json()["deployment"]["status"] == "ACTIVE"
    assert deployed.json()["deployment"]["approval_status"] == "NOT_REQUIRED"
    assert deployed.json()["environment"]["current_version_id"] == application["current_version_id"]

    public = client.get(f"/api/public/apps/{environments['dev']['slug']}")
    assert public.status_code == 200, public.text
    assert public.json()["environment"] == "dev"
    assert public.json()["environment_id"] == environments["dev"]["id"]

    run_response = client.post(
        f"/api/public/apps/{environments['dev']['slug']}/runs",
        json={"input": {"question": "环境变量验证"}},
    )
    assert run_response.status_code == 200, run_response.text
    run_id = run_response.json()["id"]
    for _ in range(40):
        status = client.get(f"/api/public/apps/{environments['dev']['slug']}/runs/{run_id}").json()[
            "status"
        ]
        if status in {"SUCCEEDED", "FAILED"}:
            break
        time.sleep(0.02)
    assert status == "SUCCEEDED"
    completed = client.get(f"/api/public/apps/{environments['dev']['slug']}/runs/{run_id}").json()
    assert completed["output_data"]["result"]["tenant"] == "dev-governed"
    assert completed["output_data"]["result"]["threshold"] == 100
    assert completed["output_data"]["result"]["_environment"]["name"] == "dev"
    with SessionLocal() as db:
        run = db.get(Run, run_id)
        assert run is not None
        assert run.environment_id == environments["dev"]["id"]
        environment = db.get(Environment, run.environment_id)
        provider = get_environment_model_provider(db, run.workspace_id, run.environment_id)
        assert environment is not None
        assert isinstance(provider, DeepSeekProvider)


def test_staging_prod_approval_promotion_and_environment_rollback(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    app_id = application["id"]
    environments = _environment_map(client, auth_headers, app_id)
    staging = environments["staging"]
    prod = environments["prod"]
    v1 = application["current_version_id"]

    staging_request = client.post(
        f"/api/apps/{app_id}/environments/{staging['id']}/deploy",
        headers=auth_headers,
        json={"version_id": v1, "access_type": "INTERNAL"},
    )
    assert staging_request.status_code == 200, staging_request.text
    assert staging_request.json()["deployment"]["status"] == "PENDING_APPROVAL"
    assert staging_request.json()["environment"]["current_version_id"] is None
    approved_staging = _approve(
        client,
        auth_headers,
        app_id,
        staging_request.json()["deployment"]["id"],
    )
    assert approved_staging["environment"]["current_version_id"] == v1

    promotion = client.post(
        f"/api/apps/{app_id}/environments/{prod['id']}/promote",
        headers=auth_headers,
        json={
            "source_environment_id": staging["id"],
            "access_type": "INTERNAL",
        },
    )
    assert promotion.status_code == 200, promotion.text
    assert promotion.json()["deployment"]["action"] == "PROMOTE"
    assert promotion.json()["deployment"]["status"] == "PENDING_APPROVAL"
    approved_prod = _approve(client, auth_headers, app_id, promotion.json()["deployment"]["id"])
    assert approved_prod["environment"]["current_version_id"] == v1

    dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    dsl["metadata"]["change_summary"] = "环境治理 v2"
    dsl["application"]["description"] = "第二个不可变版本"
    saved = client.put(f"/api/apps/{app_id}/dsl", headers=auth_headers, json=dsl)
    assert saved.status_code == 200, saved.text
    v2 = saved.json()["version_id"]

    staging_v2 = client.post(
        f"/api/apps/{app_id}/environments/{staging['id']}/deploy",
        headers=auth_headers,
        json={"version_id": v2},
    ).json()
    _approve(client, auth_headers, app_id, staging_v2["deployment"]["id"])
    prod_v2 = client.post(
        f"/api/apps/{app_id}/environments/{prod['id']}/promote",
        headers=auth_headers,
        json={"source_environment_id": staging["id"]},
    ).json()
    _approve(client, auth_headers, app_id, prod_v2["deployment"]["id"])

    rollback = client.post(
        f"/api/apps/{app_id}/environments/{prod['id']}/rollback",
        headers=auth_headers,
        json={"version_id": v1},
    )
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["deployment"]["action"] == "ROLLBACK"
    assert rollback.json()["deployment"]["status"] == "PENDING_APPROVAL"
    rolled_back = _approve(client, auth_headers, app_id, rollback.json()["deployment"]["id"])
    assert rolled_back["environment"]["current_version_id"] == v1

    history = _environment_map(client, auth_headers, app_id)["prod"]["deployments"]
    assert [item["action"] for item in history[:3]] == [
        "ROLLBACK",
        "PROMOTE",
        "PROMOTE",
    ]
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(Deployment).where(
                    Deployment.id == rollback.json()["deployment"]["id"],
                    Deployment.status == "ACTIVE",
                )
            )
            is not None
        )
        actions = set(
            db.scalars(
                select(AuditLog.action).where(
                    AuditLog.resource_id == rollback.json()["deployment"]["id"]
                )
            )
        )
        assert {
            "deployment.rollback.request",
            "deployment.rollback.activate",
            "deployment.approve",
        } <= actions


def test_non_admin_cannot_approve_staging_deployment(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    environments = _environment_map(client, auth_headers, application["id"])
    request = client.post(
        f"/api/apps/{application['id']}/environments/{environments['staging']['id']}/deploy",
        headers=auth_headers,
        json={"version_id": application["current_version_id"]},
    )
    assert request.status_code == 200

    # The seeded member is ADMIN; verify the authorization dependency directly by
    # downgrading only for this request and restoring it afterwards.
    from app.models import WorkspaceMember

    with SessionLocal() as db:
        member = db.scalar(select(WorkspaceMember))
        assert member is not None
        original_role = member.role
        member.role = "EDITOR"
        db.commit()
    try:
        denied = client.post(
            f"/api/apps/{application['id']}/deployments/{request.json()['deployment']['id']}/approve",
            headers=auth_headers,
            json={"comment": "越权审批"},
        )
        assert denied.status_code == 403
    finally:
        with SessionLocal() as db:
            member = db.scalar(select(WorkspaceMember))
            assert member is not None
            member.role = original_role
            db.commit()
