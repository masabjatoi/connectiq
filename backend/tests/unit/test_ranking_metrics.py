import uuid

from app.modules.career.service import external_key
from app.modules.priorities.evaluation import metrics


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


def test_only_judged_people_count() -> None:
    a, b, c, d = _ids(4)
    m = metrics([a, b, c, d], {a: True, c: False})
    at10 = m.at[0]
    assert (at10.judged, at10.relevant, at10.precision, at10.recall) == (2, 1, 0.5, 1.0)
    assert at10.ndcg == 1.0  # the relevant person is the first judged one
    assert m.enough is False


def test_ndcg_drops_when_the_relevant_person_is_lower() -> None:
    a, b = _ids(2)
    m = metrics([a, b], {a: False, b: True})
    assert m.at[0].ndcg is not None and 0 < m.at[0].ndcg < 1


def test_nothing_judged_reads_as_unknown_not_zero() -> None:
    a, b = _ids(2)
    m = metrics([a, b], {})
    assert m.at[0].precision is None and m.at[0].recall is None and m.at[0].ndcg is None


def test_top_k_cuts_the_list() -> None:
    ids = _ids(25)
    m = metrics(ids, {ids[22]: True, ids[0]: False})
    at10, at20 = m.at
    assert at10.relevant == 0 and at10.precision == 0.0 and at10.ndcg == 0.0
    assert at20.judged == 1 and at20.recall == 0.0


def test_linkedin_links_are_recognized_however_written() -> None:
    assert external_key("https://www.linkedin.com/jobs/view/4123456789/") == "linkedin-job:4123456789"
    assert (
        external_key("https://linkedin.com/jobs/view/senior-dev-4123456789?trk=a")
        == "linkedin-job:4123456789"
    )
    assert (
        external_key("https://www.linkedin.com/jobs/collections/?currentJobId=4123456789")
        == "linkedin-job:4123456789"
    )
    post = "linkedin-post:7212345678901234567"
    assert external_key("https://www.linkedin.com/feed/update/urn:li:activity:7212345678901234567/") == post
    assert external_key("https://www.linkedin.com/posts/x_y-activity-7212345678901234567-AbCd") == post
    assert external_key("https://example.com/careers/42") is None and external_key(None) is None
