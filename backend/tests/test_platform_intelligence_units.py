"""Unit tests for the platform-intelligence pure helpers.

These helpers feed the platform-admin cost and compliance views. They take
plain values only, so every branch is exercised directly: price-book lookup,
framework readiness scoring, and cost recommendation assembly, including the
fail-closed edges (blank model names, missing controls, unknown statuses).
"""

from __future__ import annotations

import pytest

from app.services.platform_intelligence import (
    DEFAULT_MODEL_PRICE_PER_MTOK,
    MODEL_PRICE_PER_MTOK,
    _cost_recommendations,
    _framework_readiness,
    _price_for_model,
    _round,
    _share,
)

# ── _price_for_model ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openai/gpt-5.5", 5.00),
        ("anthropic/claude-sonnet-4", 6.00),
        ("google/gemini-2.5-flash", 0.30),
        ("deepseek/deepseek-chat", 0.28),
        ("openai.gpt-oss-20b-1:0", 0.20),
    ],
)
def test_price_for_exact_price_book_models(model: str, expected: float) -> None:
    assert _price_for_model(model) == expected
    assert MODEL_PRICE_PER_MTOK[model] == expected


def test_price_for_model_trims_and_ignores_case() -> None:
    assert _price_for_model("  openai/gpt-5.5  ") == 5.00
    assert _price_for_model("OPENAI/GPT-5.5") == 5.00
    assert _price_for_model(" Anthropic/Claude-Sonnet-4 ") == 6.00


def test_price_for_model_matches_bare_and_versioned_names() -> None:
    # Message metadata may carry the bare model name without the provider
    # prefix, or a dated provider variant of a priced model.
    assert _price_for_model("gpt-5.5") == 5.00
    assert _price_for_model("anthropic/claude-sonnet-4-20250514") == 6.00
    assert _price_for_model("google/gemini-2.5-pro-preview") == 3.50


@pytest.mark.parametrize("model", [None, "", "   ", "\t\n"])
def test_price_for_blank_model_uses_default(model: str | None) -> None:
    # A blank name must not substring-match the first price-book entry.
    assert _price_for_model(model) == DEFAULT_MODEL_PRICE_PER_MTOK


@pytest.mark.parametrize("model", ["unknown", "acme/never-heard-of-it", "gpt-99-ultra"])
def test_price_for_unknown_model_uses_default(model: str) -> None:
    assert _price_for_model(model) == DEFAULT_MODEL_PRICE_PER_MTOK


# ── _framework_readiness ─────────────────────────────────────────────────────


def _controls(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"control": name, "status": status} for name, status in pairs]


def test_readiness_all_pass_is_100() -> None:
    controls = _controls(("Audit logging", "pass"), ("Access control", "pass"))
    assert _framework_readiness(controls, ["Audit logging", "Access control"]) == 100


def test_readiness_weights_partial_as_half() -> None:
    controls = _controls(("A", "pass"), ("B", "partial"))
    assert _framework_readiness(controls, ["A", "B"]) == 75
    controls = _controls(("A", "partial"), ("B", "fail"))
    assert _framework_readiness(controls, ["A", "B"]) == 25


def test_readiness_rounds_to_nearest_percent() -> None:
    controls = _controls(("A", "pass"), ("B", "fail"), ("C", "fail"))
    assert _framework_readiness(controls, ["A", "B", "C"]) == 33
    controls = _controls(("A", "pass"), ("B", "pass"), ("C", "fail"))
    assert _framework_readiness(controls, ["A", "B", "C"]) == 67


def test_readiness_missing_required_controls_score_zero() -> None:
    # A framework must not read as ready because the controls that are
    # absent from the list were silently dropped from the denominator.
    controls = _controls(("A", "pass"))
    assert _framework_readiness(controls, ["A", "B", "C"]) == 33
    assert _framework_readiness([], ["A", "B"]) == 0


def test_readiness_no_required_controls_is_zero() -> None:
    assert _framework_readiness(_controls(("A", "pass")), []) == 0
    assert _framework_readiness([], []) == 0


def test_readiness_ignores_controls_outside_the_framework() -> None:
    controls = _controls(("A", "pass"), ("Unrelated", "fail"))
    assert _framework_readiness(controls, ["A"]) == 100


def test_readiness_unknown_status_scores_zero() -> None:
    # Only the exact pass/partial vocabulary earns credit; anything else,
    # including differently cased values, fails closed.
    for status in ["fail", "unknown", "Pass", "PASS", "", "enforced"]:
        controls = _controls(("A", status))
        assert _framework_readiness(controls, ["A"]) == 0, status


def test_readiness_duplicate_entries_do_not_inflate_score() -> None:
    controls = _controls(("A", "pass"), ("A", "pass"))
    assert _framework_readiness(controls, ["A", "B"]) == 50
    assert _framework_readiness(_controls(("A", "pass")), ["A", "A"]) == 100


# ── _cost_recommendations ────────────────────────────────────────────────────


def _types(recs: list[dict]) -> list[str]:
    return [rec["type"] for rec in recs]


def test_recommendations_empty_when_no_spend_and_no_margin() -> None:
    assert _cost_recommendations([], 0, None) == []
    assert _cost_recommendations([], 0, 85.0) == []


def test_recommendations_token_advice_only_with_token_volume() -> None:
    recs = _cost_recommendations([], 1, None)
    assert _types(recs) == ["cache", "prompt_optimization", "reduce_tokens"]
    assert all(rec["estimated_saving"] is None for rec in recs)
    # Zero or negative volume earns no token advice.
    assert _cost_recommendations([], 0, None) == []
    assert _cost_recommendations([], -500, None) == []


def test_recommendations_cheaper_model_saving_and_severity() -> None:
    recs = _cost_recommendations([{"model": "openai/gpt-5.5", "cost": 100.0}], 0, None)
    assert _types(recs) == ["cheaper_model"]
    assert recs[0]["estimated_saving"] == 90.0
    assert recs[0]["severity"] == "high"
    assert "google/gemini-2.5-flash" in recs[0]["title"]
    assert "90%" in recs[0]["detail"]


def test_recommendations_cheaper_model_severity_boundary() -> None:
    at_boundary = _cost_recommendations(
        [{"model": "openai/gpt-5.5", "cost": 50.0}], 0, None
    )
    assert at_boundary[0]["severity"] == "medium"
    assert at_boundary[0]["estimated_saving"] == 45.0
    above = _cost_recommendations([{"model": "openai/gpt-5.5", "cost": 50.01}], 0, None)
    assert above[0]["severity"] == "high"


def test_recommendations_cheaper_model_saving_rounds_to_cents() -> None:
    recs = _cost_recommendations(
        [{"model": "anthropic/claude-sonnet-4", "cost": 33.33}], 0, None
    )
    assert recs[0]["estimated_saving"] == 30.66


def test_recommendations_cheaper_model_match_is_case_insensitive() -> None:
    recs = _cost_recommendations(
        [{"model": "X-AI/GROK-2-Preview", "cost": 10.0}], 0, None
    )
    assert _types(recs) == ["cheaper_model"]
    assert "deepseek/deepseek-chat" in recs[0]["title"]


@pytest.mark.parametrize("cost", [0, 0.0, -10.0])
def test_recommendations_no_cheaper_model_without_positive_cost(
    cost: float,
) -> None:
    recs = _cost_recommendations([{"model": "openai/gpt-5.5", "cost": cost}], 0, None)
    assert recs == []


def test_recommendations_unknown_or_missing_model_gets_no_substitution() -> None:
    rows = [
        {"model": "acme/never-heard-of-it", "cost": 500.0},
        {"model": None, "cost": 500.0},
        {"model": "google/gemini-2.5-flash", "cost": 500.0},
    ]
    assert _cost_recommendations(rows, 0, None) == []


def test_recommendations_only_first_five_models_considered() -> None:
    rows = [{"model": f"acme/model-{index}", "cost": 10.0} for index in range(5)]
    rows.append({"model": "openai/gpt-5.5", "cost": 999.0})
    assert _cost_recommendations(rows, 0, None) == []


def test_recommendations_keep_model_order_before_token_advice() -> None:
    rows = [
        {"model": "mistral/mistral-large", "cost": 20.0},
        {"model": "openai/gpt-5.5", "cost": 20.0},
    ]
    recs = _cost_recommendations(rows, 1000, None)
    assert _types(recs) == [
        "cheaper_model",
        "cheaper_model",
        "cache",
        "prompt_optimization",
        "reduce_tokens",
    ]
    assert "mistral/mistral-large" in recs[0]["title"]
    assert "openai/gpt-5.5" in recs[1]["title"]


@pytest.mark.parametrize("margin", [59.9, 0.0, -12.5])
def test_recommendations_low_margin_leads_the_list(margin: float) -> None:
    rows = [{"model": "openai/gpt-5.5", "cost": 100.0}]
    recs = _cost_recommendations(rows, 1000, margin)
    assert _types(recs)[0] == "margin"
    assert recs[0]["severity"] == "high"
    assert recs[0]["estimated_saving"] is None
    assert f"{margin}%" in recs[0]["title"]


@pytest.mark.parametrize("margin", [60.0, 60.1, 100.0, None])
def test_recommendations_no_margin_warning_at_or_above_target(
    margin: float | None,
) -> None:
    recs = _cost_recommendations([], 1000, margin)
    assert "margin" not in _types(recs)


# ── _round / _share ──────────────────────────────────────────────────────────


def test_round_defaults_to_two_places_and_fails_closed() -> None:
    assert _round(1.23456) == 1.23
    assert _round(1.0051, 2) == 1.01
    assert _round(2) == 2.0
    assert _round("not-a-number") == 0.0
    assert _round(None) == 0.0


def test_share_is_percentage_of_whole_or_zero() -> None:
    assert _share(1.0, 4.0) == 25.0
    assert _share(1.0, 3.0) == 33.3
    assert _share(5.0, 0.0) == 0.0
    assert _share(0.0, 0.0) == 0.0
