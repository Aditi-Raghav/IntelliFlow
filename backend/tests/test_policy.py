
import pytest

from policy import (
    evaluate_purchase,
    validate_policy,
    PolicyError
)

from fixtures.sample_policy_a import SAMPLE_POLICY_A
from fixtures.sample_policy_b import SAMPLE_POLICY_B


def test_company_a_policy():
    result = evaluate_purchase(
        1, 1500, SAMPLE_POLICY_A
    )
    assert result["required_role"] == "supervisor"


def test_company_b_policy():
    result = evaluate_purchase(
        1, 1500, SAMPLE_POLICY_B
    )
    assert result["required_role"] == "manager"


def test_different_company_thresholds():
    result = evaluate_purchase(
        1, 5000, SAMPLE_POLICY_A
    )
    assert result["required_role"] == "director"

    result = evaluate_purchase(
        1, 5000, SAMPLE_POLICY_B
    )
    assert result["required_role"] == "manager"


def test_vendor_quote_requirement():
    with pytest.raises(PolicyError):
        evaluate_purchase(
            1, 12000, SAMPLE_POLICY_B
        )

    result = evaluate_purchase(
        1, 12000, SAMPLE_POLICY_B,
        vendor_quotes=["quote1", "quote2"]
    )

    assert result["vendor_quotes_provided"] == 2


def test_ambiguous_policy_is_rejected():
    from policy import PolicyConfig, PolicyRule

    policy = PolicyConfig(
        policy_name="Ambiguous test",
        rules=[
            PolicyRule(
                rule_id="R1",
                description="Rule one",
                field="total_amount",
                operator="less_than",
                value=5000,
                required_role="manager",
                source="test"
            ),
            PolicyRule(
                rule_id="R2",
                description="Rule two",
                field="total_amount",
                operator="greater_than_or_equal",
                value=3000,
                required_role="director",
                source="test"
            )
        ]
    )

    with pytest.raises(PolicyError):
        evaluate_purchase(1, 4000, policy)


def test_invalid_quantity():
    with pytest.raises(PolicyError):
        evaluate_purchase(0, 100, SAMPLE_POLICY_A)


def test_policy_requires_source():
    from policy import PolicyConfig, PolicyRule

    policy = PolicyConfig(
        policy_name="Missing source",
        rules=[
            PolicyRule(
                rule_id="R1",
                description="Test",
                field="total_amount",
                operator="less_than",
                value=500,
                required_role="manager",
                source=""
            )
        ]
    )

    with pytest.raises(PolicyError):
        validate_policy(policy)