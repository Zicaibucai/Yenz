from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.models import User, Workspace, WorkspaceMember
from app.services.security import create_access_token, hash_password


def test_viewer_cannot_create_project(client: TestClient) -> None:
    with SessionLocal() as db:
        workspace = db.scalar(select(Workspace).where(Workspace.slug == "yenz-demo"))
        assert workspace is not None
        viewer = User(
            email="viewer@yenz.test",
            name="Viewer",
            password_hash=hash_password("Viewer123!"),
        )
        db.add(viewer)
        db.flush()
        db.add(
            WorkspaceMember(
                workspace_id=workspace.id,
                user_id=viewer.id,
                role="VIEWER",
            )
        )
        db.commit()
        token = create_access_token(viewer.id)

    response = client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Viewer 不应创建"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "权限不足"
