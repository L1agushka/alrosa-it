
import pytest

from app.services.nlp_matcher import SoftwareMatcher


@pytest.fixture
def matcher():
    return SoftwareMatcher()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Chrome", "Google Chrome"),
        ("хром", "Google Chrome"),
        ("автокад", "AutoCAD"),
        ("autocad", "AutoCAD"),
        ("photoshop", "Adobe Photoshop"),
        ("telegram", "Telegram"),
        ("wireshark", "Wireshark"),
        ("docker", "Docker"),
    ],
)
def test_known_software_aliases_are_normalized(
    matcher, name, expected
):
    result = matcher.match(name)

    assert result["matched"] is True
    assert result["is_software"] is True
    assert result["normalized_name"] == expected


@pytest.mark.parametrize(
    "name",
    [
        "",
        "   ",
        None,
    ],
)
def test_empty_input_is_not_recognized(matcher, name):
    result = matcher.match(name)

    assert result["matched"] is False
    assert result["is_software"] is False


def test_unknown_software_requires_manual_review(matcher):
    result = matcher.match("unknown-enterprise-package-93827")

    assert result["matched"] is False
    assert result["is_software"] is None
    assert result["status"] == "manual_check"
    assert result["candidates"] == []
    assert "Ручная проверка" in result["method"]


def test_matching_result_contains_valid_confidence(matcher):
    result = matcher.match("Chrome")

    assert 0 <= result["confidence_pct"] <= 100
    assert 0 <= result["cosine_similarity"] <= 1
    assert isinstance(result["candidates"], list)
    assert len(result["candidates"]) == 1


def test_custom_blocker_has_priority_over_dictionary(matcher):
    result = matcher.match(
        "Chrome",
        custom_rules=[
            {
                "pattern": "chrome",
                "software_name": "Запрещённый браузер",
                "status": "blocker",
                "note": "Запрещено политикой подразделения",
                "alternative": "Яндекс Браузер",
            }
        ],
    )

    assert result["matched"] is True
    assert result["status"] == "blocker"
    assert result["normalized_name"] == "Запрещённый браузер"
    assert result["method"] == "🛡 Правило группы"


def test_custom_native_ready_rule_requires_exact_match(matcher):
    rules = [
        {
            "pattern": "chrome",
            "software_name": "Approved Chrome",
            "status": "native_ready",
        }
    ]

    exact = matcher.match("chrome", custom_rules=rules)
    extended = matcher.match("chrome enterprise", custom_rules=rules)

    assert exact["normalized_name"] == "Approved Chrome"
    assert exact["status"] == "native_ready"

    assert extended["normalized_name"] != "Approved Chrome"


def test_custom_rule_returns_explanation(matcher):
    result = matcher.match(
        "special-app",
        custom_rules=[
            {
                "pattern": "special-app",
                "software_name": "Special Application",
                "status": "blocker",
                "note": "Не поддерживается",
                "alternative": "Alternative App",
            }
        ],
    )

    assert result["policy"] == "Не поддерживается"
    assert result["domestic_alt"] == "Alternative App"
    assert result["confidence_pct"] == 100.0
    assert len(result["candidates"]) == 1


def test_clean_query_removes_installer_suffix_and_architecture(matcher):
    result = matcher.match("chrome_x64_setup.exe")

    assert result["matched"] is True
    assert result["normalized_name"] == "Google Chrome"


def test_unknown_program_is_not_given_fake_confidence(matcher):
    result = matcher.match("completely-unknown-app-847392")

    assert result["status"] == "manual_check"
    assert "confidence_pct" not in result
    assert "cosine_similarity" not in result
