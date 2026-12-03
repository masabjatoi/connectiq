"""The processing lifecycle: queued -> processing -> completed / failed, retries and idempotency."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError

from app.db.session import unit_of_work
from app.modules.connections.models import Connection, RowIssue
from app.modules.jobs import pipeline, tasks
from app.modules.jobs.models import ProcessingJob
from app.modules.uploads.models import UploadContent
from tests.helpers import SAMPLE_ROWS, make_csv, process, upload


def _job(job_id: str) -> ProcessingJob:
    with unit_of_work() as s:
        job = s.get(ProcessingJob, uuid.UUID(job_id))
        assert job is not None
        s.expunge(job)
        return job


def _count(model: Any, job_id: str) -> int:
    with unit_of_work() as s:
        return int(
            s.scalar(select(func.count()).select_from(model).where(model.job_id == uuid.UUID(job_id))) or 0
        )


def test_full_lifecycle(user_client: TestClient, sent: list[tuple[str, tuple[Any, ...]]]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    response = process(user_client, up["id"], {"categories": ["founder"]})
    assert response.status_code == 202
    job = response.json()
    assert job["status"] == "queued" and job["progress"] == 0
    assert job["filters"] == {"categories": ["founder"]}
    assert sent == [("jobs.process", (job["id"],))]

    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.COMPLETED
    done = user_client.get(f"/api/v1/jobs/{job['id']}").json()
    assert done["status"] == "completed" and done["progress"] == 100 and done["attempts"] == 1
    assert (done["valid_rows"], done["skipped_rows"], done["duplicate_rows"]) == (6, 1, 1)
    counts = {c["key"]: c["count"] for c in done["category_counts"]}
    assert counts["founder"] == 1 and counts["hr_recruitment"] == 2 and counts["unknown"] == 1
    assert done["rules_version"]
    assert user_client.get(f"/api/v1/uploads/{up['id']}").json()["job_status"] == "completed"
    # The temporary copy of the file is gone once results are saved.
    with unit_of_work() as s:
        assert s.get(UploadContent, uuid.UUID(up["id"])) is None


def test_task_is_sent_only_after_the_job_is_committed(user_client: TestClient) -> None:
    from app.core import tasks as core_tasks

    seen: list[str | None] = []

    def sender(name: str, args: tuple[Any, ...]) -> None:
        with unit_of_work() as s:  # a separate connection: sees only committed data
            job = s.get(ProcessingJob, uuid.UUID(args[0]))
            seen.append(job.status if job else None)

    core_tasks.set_sender_for_tests(sender)
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    process(user_client, up["id"])
    assert seen == ["queued"]


def test_duplicate_process_requests_return_the_same_job(user_client: TestClient, sent: list[Any]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    first = process(user_client, up["id"]).json()
    again = process(user_client, up["id"])
    assert again.status_code == 200 and again.json()["id"] == first["id"]
    assert len(sent) == 1
    pipeline.run(uuid.UUID(first["id"]))
    after = process(user_client, up["id"])
    assert after.json()["id"] == first["id"] and after.json()["status"] == "completed"


def test_running_twice_does_not_duplicate_results(user_client: TestClient, sent: list[Any]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.COMPLETED
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.SKIPPED  # a redelivered task
    assert _count(Connection, job["id"]) == 6
    assert _count(RowIssue, job["id"]) == 2


def test_progress_is_saved_while_processing(
    user_client: TestClient,
    sent: list[Any],
    settings_override: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_override(progress_every_rows=2)
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    seen: list[int] = []
    original = pipeline._set_progress

    def spy(job_id: uuid.UUID, n: int) -> None:
        original(job_id, n)
        seen.append(_job(str(job_id)).processed_rows)

    monkeypatch.setattr(pipeline, "_set_progress", spy)
    pipeline.run(uuid.UUID(job["id"]))
    assert seen == [2, 4, 6, 8]


def test_bad_file_content_fails_safely_and_can_be_retried(user_client: TestClient, sent: list[Any]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    good = None
    with unit_of_work() as s:  # simulate content that no longer parses (e.g. a stored file got damaged)
        content = s.get(UploadContent, uuid.UUID(up["id"]))
        assert content is not None
        good = bytes(content.content)
        content.content = good + b'"unclosed\n'
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.FAILED
    failed = user_client.get(f"/api/v1/jobs/{job['id']}").json()
    assert failed["status"] == "failed" and failed["error_code"] == "file.malformed" and failed["retryable"]
    assert "unclosed" not in (failed["error_message"] or "")
    assert user_client.get(f"/api/v1/jobs/{job['id']}/connections").status_code == 409
    # The file is kept for a retry; fix the content and retry.
    with unit_of_work() as s:
        content = s.get(UploadContent, uuid.UUID(up["id"]))
        assert content is not None
        content.content = good
    retried = user_client.post(f"/api/v1/jobs/{job['id']}/retry")
    assert retried.status_code == 202 and retried.json()["status"] == "queued"
    assert sent[-1] == ("jobs.process", (job["id"],))
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.COMPLETED
    assert _job(job["id"]).attempts == 2


def test_only_failed_or_stuck_jobs_can_be_retried(user_client: TestClient, sent: list[Any]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    assert user_client.post(f"/api/v1/jobs/{job['id']}/retry").status_code == 409  # freshly queued
    pipeline.run(uuid.UUID(job["id"]))
    response = user_client.post(f"/api/v1/jobs/{job['id']}/retry")
    assert response.status_code == 409 and response.json()["error"]["code"] == "jobs.not_retryable"


def test_a_stuck_queued_job_can_be_retried(user_client: TestClient, sent: list[Any]) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    with unit_of_work() as s:  # the task was lost (e.g. the broker was down when it was sent)
        s.execute(update(ProcessingJob).values(queued_at=datetime.now(UTC) - timedelta(hours=1)))
    assert user_client.get(f"/api/v1/jobs/{job['id']}").json()["retryable"] is True
    assert user_client.post(f"/api/v1/jobs/{job['id']}/retry").status_code == 202
    assert len(sent) == 2


def test_a_crashed_worker_s_job_is_reclaimed_only_when_stale(
    user_client: TestClient, sent: list[Any]
) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    assert pipeline.claim(uuid.UUID(job["id"])) is True  # a worker took it, then died
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.SKIPPED  # not stale yet: left alone
    with unit_of_work() as s:
        s.execute(update(ProcessingJob).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
    assert (
        pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.COMPLETED
    )  # the redelivered task finishes it
    assert _job(job["id"]).attempts == 2


def test_transient_errors_requeue_then_retry_with_backoff(
    user_client: TestClient, sent: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    job_id = uuid.UUID(job["id"])
    real_load = pipeline._load

    def database_down(_: uuid.UUID) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(pipeline, "_load", database_down)
    outcome, delay = tasks.execute(job_id, retries=0, max_retries=3)
    assert outcome == "retry" and delay == 2
    assert _job(job["id"]).status == "queued"  # put back for the retry
    assert tasks.execute(job_id, retries=2, max_retries=3) == ("retry", 8)

    outcome, delay = tasks.execute(job_id, retries=3, max_retries=3)  # out of retries
    assert (outcome, delay) == ("failed", None)
    failed = _job(job["id"])
    assert failed.status == "failed" and failed.error_code == "processing.unavailable"

    monkeypatch.setattr(pipeline, "_load", real_load)  # the database is back: a manual retry completes it
    assert user_client.post(f"/api/v1/jobs/{job['id']}/retry").status_code == 202
    assert tasks.execute(job_id, retries=0, max_retries=3) == ("completed", None)


def test_unexpected_errors_fail_the_job_with_a_safe_message(
    user_client: TestClient, sent: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()

    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("secret internal detail: Ada Lovelace")

    monkeypatch.setattr(pipeline.transform, "transform", boom)
    assert tasks.execute(uuid.UUID(job["id"]), retries=0, max_retries=3) == ("failed", None)
    body = user_client.get(f"/api/v1/jobs/{job['id']}").json()
    assert body["error_code"] == "processing.error"
    assert "Ada" not in body["error_message"] and "secret" not in body["error_message"]
    with unit_of_work() as s:  # the file is kept for a retry
        assert s.get(UploadContent, uuid.UUID(up["id"])) is not None


def test_deleting_the_upload_during_processing_is_safe(
    user_client: TestClient, sent: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    up = upload(user_client, make_csv(SAMPLE_ROWS)).json()
    job = process(user_client, up["id"]).json()
    original = pipeline.transform.transform

    def delete_midway(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        assert user_client.delete(f"/api/v1/uploads/{up['id']}").status_code == 204
        return result

    monkeypatch.setattr(pipeline.transform, "transform", delete_midway)
    assert pipeline.run(uuid.UUID(job["id"])) == pipeline.Outcome.SKIPPED
    assert _count(Connection, job["id"]) == 0
    assert user_client.get(f"/api/v1/jobs/{job['id']}").status_code == 404


def test_celery_task_wiring(monkeypatch: pytest.MonkeyPatch) -> None:
    """The registered task delegates to `execute` and asks Celery to retry with the computed delay."""
    from app.worker import celery_app

    assert "jobs.process" in celery_app.tasks
    task = celery_app.tasks["jobs.process"]
    assert task.max_retries == 3
    assert celery_app.conf.task_acks_late is True and celery_app.conf.task_reject_on_worker_lost is True
    calls: list[tuple[uuid.UUID, int]] = []

    def fake_execute(job_id: uuid.UUID, retries: int, max_retries: int) -> tuple[str, int | None]:
        calls.append((job_id, retries))
        return "completed", None

    monkeypatch.setattr(tasks, "execute", fake_execute)
    job_id = uuid.uuid4()
    assert task.apply(args=[str(job_id)]).get() == "completed"
    assert calls == [(job_id, 0)]


def test_worker_process_loads_every_model_on_its_own() -> None:
    """Celery imports only app.worker; the models it touches must still resolve their foreign keys."""
    import subprocess
    import sys

    code = (
        "import app.worker, app.modules.jobs.tasks\n"
        "from sqlalchemy.orm import configure_mappers\n"
        "from app.db.base import Base\n"
        "configure_mappers()\n"
        "assert {'users', 'uploads', 'processing_jobs', 'connections'} <= set(Base.metadata.tables)\n"
        "for t in Base.metadata.sorted_tables: [fk.column for fk in t.foreign_keys]\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
