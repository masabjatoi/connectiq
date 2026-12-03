from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import unit_of_work
from app.modules.uploads.models import Upload, UploadContent
from tests.conftest import new_client
from tests.helpers import SAMPLE_ROWS, make_csv, row, upload


def test_upload_returns_file_information(user_client: TestClient) -> None:
    response = upload(user_client, make_csv(SAMPLE_ROWS))
    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "Connections.csv"
    assert body["data_rows"] == len(SAMPLE_ROWS)
    assert body["delimiter"] == "comma"
    assert [c["field"] for c in body["matched_columns"]] == [
        "first_name",
        "last_name",
        "profile_url",
        "email",
        "company",
        "position",
        "connected_on",
    ]
    assert body["job_id"] is None and body["duplicate"] is False


def test_same_file_twice_returns_the_same_upload(user_client: TestClient) -> None:
    first = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    second = upload(user_client, make_csv(SAMPLE_ROWS), name="copy.csv")
    assert second.status_code == 200
    assert second.json()["id"] == first["id"] and second.json()["duplicate"] is True
    with unit_of_work() as s:
        assert s.scalar(select(func.count()).select_from(Upload)) == 1


def test_validation_errors_are_clear_and_nothing_is_stored(user_client: TestClient) -> None:
    missing = upload(user_client, b"First Name,Last Name,Company\nAda,Lovelace,X\n")
    assert missing.status_code == 422
    error = missing.json()["error"]
    assert error["code"] == "file.missing_columns"
    assert error["message"] == "The file is missing required columns: URL."
    assert error["request_id"]
    wrong_type = upload(user_client, make_csv([row()]), name="connections.xlsx")
    assert wrong_type.json()["error"]["code"] == "file.unsupported_type"
    with unit_of_work() as s:
        assert s.scalar(select(func.count()).select_from(Upload)) == 0


def test_oversized_upload_is_refused_before_parsing(
    user_client: TestClient, settings_override: Callable[..., None]
) -> None:
    settings_override(max_upload_mb=1)
    big = make_csv([row(slug=f"p{i}", company="x" * 200) for i in range(6000)])
    assert len(big) > 1024 * 1024
    response = upload(user_client, big)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request.too_large"


def test_path_like_file_names_are_only_display_text(user_client: TestClient) -> None:
    response = upload(user_client, make_csv([row()]), name="../../etc/passwd.csv")
    assert response.status_code == 201
    assert response.json()["filename"] == "passwd.csv"


def test_uploads_need_a_signed_in_user_and_the_csrf_header(client: TestClient) -> None:
    assert upload(client, make_csv([row()])).status_code == 401
    bare = new_client()
    bare.headers.pop("X-Requested-With")
    response = upload(bare, make_csv([row()]))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "request.missing_csrf_header"


def test_list_and_delete_uploads(user_client: TestClient) -> None:
    a = upload(user_client, make_csv([row(slug="a")])).json()
    b = upload(user_client, make_csv([row(slug="b")])).json()
    listing = user_client.get("/api/v1/uploads").json()
    assert [u["id"] for u in listing["items"]] == [b["id"], a["id"]]  # newest first
    assert listing["total"] == 2
    assert user_client.delete(f"/api/v1/uploads/{a['id']}").status_code == 204
    assert user_client.get(f"/api/v1/uploads/{a['id']}").status_code == 404
    with unit_of_work() as s:
        assert s.scalar(select(func.count()).select_from(UploadContent)) == 1
