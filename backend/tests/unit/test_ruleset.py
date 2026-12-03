"""The rule engine on generic titles. None of these come from a real file."""

from app.modules.connections.rules import RULES_VERSION, classify, seniority
from app.modules.connections.ruleset import BUILTIN, Ruleset, UserRule, normalize_phrase, ruleset_version


def rule(
    phrase: str,
    *,
    match: str = "contains",
    add: tuple[str, ...] = (),
    remove: tuple[str, ...] = (),
    level: str | None = None,
    id: str = "r",
) -> UserRule:  # noqa: A002
    kind = "seniority" if level else "category"
    return UserRule(id=id, kind=kind, match=match, phrase=phrase, add=add, remove=remove, level=level)  # type: ignore[arg-type]


def test_without_own_rules_it_is_the_builtin_answer() -> None:
    for title in ("Co-Founder & CEO", "Talent Acquisition Partner", "Barista", "Senior Nurse", None, ""):
        result = BUILTIN.classify(title)
        assert result.categories == classify(title).categories
        assert result.seniority == seniority(title)
        assert result.matched == ()


def test_contains_adds_a_category_in_any_current_role() -> None:
    rs = Ruleset((rule("venture capital", add=("finance", "founder"), id="vc"),))
    assert rs.classify("Associate, Venture Capital").categories == ("founder", "finance")
    assert rs.classify("Writer | Venture Capital Scout").matched == ("vc",)
    # Whole words only, and never in a past role or in the company name.
    assert rs.classify("Venture Capitalist").matched == ()
    assert rs.classify("Ex-Venture Capital | Teacher").matched == ()
    assert rs.classify("Analyst at Venture Capital Partners").matched == ()


def test_exact_matches_the_whole_title_ignoring_case_spacing_and_abbreviations() -> None:
    rs = Ruleset((rule("Sr. Visionary", match="exact", add=("consulting",), id="x"),))
    assert rs.classify("  senior   VISIONARY ").categories == ("consulting",)
    assert rs.classify("Senior Visionary and Dreamer").categories == ("other",)


def test_remove_beats_add_and_other_appears_only_when_nothing_is_left() -> None:
    rs = Ruleset(
        (
            rule("consultant", add=("technology",), remove=("consulting",), id="a"),
            rule("sap consultant", remove=("technology",), id="b"),
        )
    )
    assert rs.classify("Software Consultant").categories == ("technology",)
    assert rs.classify("SAP Consultant").categories == ("other",)
    assert rs.classify("SAP Consultant").matched == ("a", "b")


def test_seniority_rules_override_and_the_highest_wins() -> None:
    rs = Ruleset(
        (
            rule("associate", level="entry", id="a"),
            rule("partner", level="executive", id="p"),
        )
    )
    assert seniority("Associate Product Manager") == "senior"  # built-in: "manager"
    assert rs.classify("Associate Product Manager").seniority == "entry"
    assert rs.classify("Associate Partner").seniority == "executive"


def test_an_added_founder_category_makes_the_level_executive() -> None:
    rs = Ruleset((rule("owner operator", add=("founder",)),))
    result = rs.classify("Owner Operator")
    assert result.categories == ("founder",) and result.seniority == "executive"


def test_custom_categories_follow_the_builtin_ones_in_creation_order() -> None:
    rs = Ruleset(
        (rule("angel investor", add=("c_inv", "finance")), rule("alumni", add=("c_alu",))),
        custom_categories=("c_alu", "c_inv"),
    )
    assert rs.classify("Angel Investor | Alumni Mentor").categories == ("finance", "c_alu", "c_inv")
    # A key that isn't one of the user's categories (a deleted one) is ignored.
    assert Ruleset((rule("angel investor", add=("c_gone",)),)).classify("Angel Investor").categories == (
        "finance",
    )


def test_no_position_is_unknown_whatever_the_rules() -> None:
    rs = Ruleset((rule("anything", add=("finance",)),))
    assert rs.classify(None).categories == ("unknown",)
    assert rs.classify(" ").seniority == "unknown"


def test_version_combines_builtin_and_user_revision() -> None:
    assert Ruleset(revision=7).version == ruleset_version(7) == f"{RULES_VERSION}/7"
    assert normalize_phrase("  HR-Mgr. ") == "hr manager"
