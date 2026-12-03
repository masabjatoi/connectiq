"""Users never reach each other's uploads, jobs or results: everything answers 404."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.db.session import unit_of_work
from app.modules.connections.filters import ConnectionFilters
from app.modules.connections.repository import ConnectionRepository
from app.modules.jobs.repository import JobRepository
from app.modules.uploads.repository import UploadRepository
from tests.conftest import new_client, sign_up
from tests.helpers import SAMPLE_ROWS, completed_job, make_csv, upload


def test_other_users_get_404_everywhere(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)
    upload_id = job["upload_id"]
    intruder = new_client()
    sign_up(intruder, "intruder@example.com")
    for path in (
        f"/api/v1/uploads/{upload_id}",
        f"/api/v1/jobs/{job['id']}",
        f"/api/v1/jobs/{job['id']}/connections",
        f"/api/v1/jobs/{job['id']}/issues",
        f"/api/v1/jobs/{job['id']}/export.csv",
    ):
        response = intruder.get(path)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "resource.not_found"
    assert intruder.post(f"/api/v1/uploads/{upload_id}/process", json={}).status_code == 404
    assert intruder.post(f"/api/v1/jobs/{job['id']}/retry").status_code == 404
    assert intruder.delete(f"/api/v1/uploads/{upload_id}").status_code == 404
    assert intruder.get("/api/v1/uploads").json()["total"] == 0
    # The owner still has everything.
    assert user_client.get(f"/api/v1/jobs/{job['id']}/connections").json()["total"] == 6


def test_the_same_file_is_a_separate_upload_for_each_user(user_client: TestClient) -> None:
    mine = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    other = new_client()
    sign_up(other, "other@example.com")
    theirs = upload(other, make_csv(SAMPLE_ROWS))
    assert theirs.status_code == 201 and theirs.json()["id"] != mine["id"]


def test_repositories_filter_on_the_owner_in_sql(user_client: TestClient, sent: list[Any]) -> None:
    job = completed_job(user_client)
    stranger = uuid.uuid4()
    with unit_of_work() as s:
        assert UploadRepository(s, stranger).find(uuid.UUID(job["upload_id"])) is None
        assert JobRepository(s, stranger).by_upload(uuid.UUID(job["upload_id"])) is None
        stmt = ConnectionRepository(s, stranger).filtered(uuid.UUID(job["id"]), ConnectionFilters())
        assert s.scalars(stmt).all() == []
        assert "owner_id" in str(stmt)
