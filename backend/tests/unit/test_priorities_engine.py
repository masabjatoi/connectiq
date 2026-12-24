"""Phase 8: the deterministic scoring engine and the built-in objective weights."""

from datetime import UTC, date, datetime

import pytest

from app.modules.priorities import engine
from app.modules.priorities.engine import Preferences, Signals
from app.modules.priorities.objectives import BY_KEY, DIMENSIONS, OBJECTIVES
from app.modules.priorities.service import validate_weights

TODAY = date(2026, 12, 19)


def _score(key: str, s: Signals, prefs: Preferences | None = None) -> engine.Result:
    o = BY_KEY[key]
    return engine.score(o.weights, prefs or Preferences(), s, TODAY, o.label)


FOUNDER = Signals(
    position="Co-founder & CEO",
    company_name="Acme",
    categories=("founder",),
    seniority="executive",
    connected_on=date(2021, 3, 1),
)
RECRUITER = Signals(
    position="Senior Technical Recruiter, hiring remote engineers",
    company_name="Globex",
    categories=("hr_recruitment",),
    seniority="senior",
    connected_on=date(2026, 6, 1),
)
STUDENT = Signals(position="Student", company_name=None, categories=("student",), seniority="entry")


@pytest.mark.parametrize("o", OBJECTIVES, ids=lambda o: o.key)
def test_every_built_in_model_is_valid(o: object) -> None:
    weights = o.weights  # type: ignore[attr-defined]
    assert validate_weights(weights) is weights
    assert set(weights["dimensions"]) == set(DIMENSIONS)


def test_same_inputs_give_the_same_score_and_hash() -> None:
    a = _score("founders", FOUNDER)
    b = _score("founders", FOUNDER)
    assert a == b
    assert len(a.inputs_hash) == 64


def test_hash_changes_with_data_and_weights_but_not_within_a_month() -> None:
    w = BY_KEY["founders"].weights
    base = engine.inputs_hash(w, Preferences(), FOUNDER, TODAY)
    assert engine.inputs_hash(w, Preferences(), FOUNDER, date(2026, 12, 2)) == base
    assert engine.inputs_hash(w, Preferences(), FOUNDER, date(2027, 1, 2)) != base
    moved = Signals(**{**FOUNDER.__dict__, "position": "Founder, Stealth"})
    assert engine.inputs_hash(w, Preferences(), moved, TODAY) != base
    assert (
        engine.inputs_hash(
            {**w, "dimensions": {**w["dimensions"]}, "note": "x"}, Preferences(), FOUNDER, TODAY
        )
        != base
    )
    assert engine.inputs_hash(w, Preferences(countries=("Pakistan",)), FOUNDER, TODAY) != base


def test_one_person_scores_differently_for_different_objectives() -> None:
    founders = _score("founders", FOUNDER).score
    recruiters = _score("recruiters_hiring_managers", FOUNDER).score
    assert founders > recruiters
    assert _score("recruiters_hiring_managers", RECRUITER).score > _score("founders", RECRUITER).score


def test_the_right_people_rank_first() -> None:
    assert _score("founders", FOUNDER).score > _score("founders", STUDENT).score
    assert (
        _score("recruiters_hiring_managers", RECRUITER).score
        > _score("recruiters_hiring_managers", STUDENT).score
    )
    assert (
        _score("international_remote_jobs", RECRUITER).score
        > _score("international_remote_jobs", STUDENT).score
    )


def test_unknown_country_is_missing_not_a_mismatch() -> None:
    result = _score("remote_jobs_pakistan", RECRUITER)  # target: Pakistan by default
    assert "country" in result.missing
    assert not [f for f in result.negatives if f.evidence == "country" and f.dimension == "fit"]
    elsewhere = _score("remote_jobs_pakistan", Signals(**{**RECRUITER.__dict__, "country": "Germany"}))
    inside = _score("remote_jobs_pakistan", Signals(**{**RECRUITER.__dict__, "country": "pakistan"}))
    assert [f.points for f in elsewhere.negatives if f.evidence == "country" and f.dimension == "fit"] == [
        -15
    ]
    assert [f.points for f in inside.positives if f.evidence == "country" and f.dimension == "fit"] == [15]
    assert elsewhere.score < result.score < inside.score


def test_company_headquarters_is_not_the_persons_location() -> None:
    s = Signals(**{**RECRUITER.__dict__, "company_hq_country": "Pakistan"})
    result = _score("remote_jobs_pakistan", s)
    assert "country" in result.missing  # the person's country is still unknown
    hq = [f for f in result.positives if f.evidence == "company hq country"]
    assert hq and "headquartered" in hq[0].label


def test_preferences_override_default_countries() -> None:
    s = Signals(**{**RECRUITER.__dict__, "country": "Pakistan"})
    result = _score("remote_jobs_pakistan", s, Preferences(countries=("United Arab Emirates",)))
    assert [f.points for f in result.negatives if f.evidence == "country" and f.dimension == "fit"] == [-15]


def test_industry_and_company_type_preferences() -> None:
    prefs = Preferences(industries=("Software",), company_types=("startup",))
    unknown = _score("founders", FOUNDER, prefs)
    assert {"company industry", "company size"} <= set(unknown.missing)
    known = _score(
        "founders",
        Signals(**{**FOUNDER.__dict__, "company_industry": "software", "company_size_band": "11-50"}),
        prefs,
    )
    assert {"company industry", "company size"}.isdisjoint(known.missing)
    assert known.score > unknown.score


def test_relationship_and_recommended_action() -> None:
    sent_long_ago = Signals(
        **{**RECRUITER.__dict__, "messages_sent": 2, "last_message_at": datetime(2026, 10, 1, tzinfo=UTC)}
    )
    r = _score("recruiters_hiring_managers", sent_long_ago)
    assert r.recommended_action.startswith("Don't write again") and engine.never_answered(sent_long_ago)
    recent = Signals(**{**sent_long_ago.__dict__, "last_message_at": datetime(2026, 12, 15, tzinfo=UTC)})
    assert _score("recruiters_hiring_managers", recent).recommended_action.startswith("Don't write")
    replied = Signals(
        **{
            **recent.__dict__,
            "messages_received": 1,
            "last_reply_at": datetime(2026, 12, 16, tzinfo=UTC),
            "last_message_at": datetime(2026, 12, 16, tzinfo=UTC),
        }
    )
    rr = _score("recruiters_hiring_managers", replied)
    assert rr.recommended_action.startswith("Reply")
    you_last = Signals(**{**replied.__dict__, "last_message_at": datetime(2026, 12, 17, tzinfo=UTC)})
    assert _score("recruiters_hiring_managers", you_last).recommended_action.startswith("You wrote last")
    assert not engine.never_answered(you_last) and not engine.never_answered(RECRUITER)
    assert rr.dimensions["relationship"] > r.dimensions["relationship"]
    assert _score("recruiters_hiring_managers", RECRUITER).recommended_action.startswith("Reach out")


def test_conflicting_information_means_low_confidence() -> None:
    s = Signals(**{**FOUNDER.__dict__, "field_status": {"position": "conflicting"}})
    result = _score("founders", s)
    assert result.confidence == "low"
    assert any(f.evidence == "verification" for f in result.negatives)
    assert result.recommended_action.startswith("Check")


def test_confidence_needs_evidence_and_a_verified_fact() -> None:
    assert _score("expand_network", Signals()).confidence == "low"
    full = Signals(
        **{**FOUNDER.__dict__, "country": "Pakistan", "email": "a@b.co", "company_industry": "Software"}
    )
    # Imported data alone is not verified data.
    assert _score("expand_network", full).confidence == "medium"
    verified = Signals(**{**full.__dict__, "field_status": {"position": "manually_verified"}})
    assert _score("expand_network", verified).confidence == "high"


def test_scores_stay_between_0_and_100() -> None:
    everything = Signals(
        position="Founder, hiring, recruiting talent, remote, freelance, contract, startup",
        company_name="X",
        country="Pakistan",
        email="a@b.co",
        categories=("founder", "hr_recruitment", "c_level"),
        seniority="executive",
        connected_on=TODAY,
        messages_sent=50,
        messages_received=50,
        last_message_at=datetime(2026, 12, 18, tzinfo=UTC),
        last_reply_at=datetime(2026, 12, 18, tzinfo=UTC),
        status="in_conversation",
        company_industry="Software",
        company_hq_country="Pakistan",
        company_size_band="11-50",
    )
    for o in OBJECTIVES:
        for s in (everything, Signals()):
            r = engine.score(o.weights, Preferences(countries=("Pakistan",)), s, TODAY, o.label)
            assert 0 <= r.score <= 100
            assert all(0 <= v <= 100 for v in r.dimensions.values())


def test_do_not_contact_is_excluded() -> None:
    s = Signals(**{**FOUNDER.__dict__, "status": "do_not_contact"})
    assert engine.is_excluded(s)
    assert engine.recommend(s, "high", TODAY, "x").startswith("Don't contact")


def test_countries_match_by_name_or_code() -> None:
    prefs = Preferences(countries=("UAE",))
    dubai = _score(
        "remote_jobs_pakistan", Signals(**{**RECRUITER.__dict__, "country": "United Arab Emirates"}), prefs
    )
    assert [f.points for f in dubai.positives if f.evidence == "country" and f.dimension == "fit"] == [15]
    hq = _score("remote_jobs_pakistan", Signals(**{**RECRUITER.__dict__, "company_hq_country": "uae"}), prefs)
    assert [f.points for f in hq.positives if f.evidence == "company hq country"] == [10]
