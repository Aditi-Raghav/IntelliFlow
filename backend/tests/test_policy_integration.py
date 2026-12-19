
import pytest

import policy
import tools

from fixtures.sample_policy_a import SAMPLE_POLICY_A
from fixtures.sample_policy_b import SAMPLE_POLICY_B


def test_company_a_policy():
    result = policy.evaluate_purchase(1, 1500, SAMPLE_POLICY_A)
    assert result["required_role"] == "supervisor"


def test_company_b_policy():
    result = policy.evaluate_purchase(1, 1500, SAMPLE_POLICY_B)
    assert result["required_role"] == "manager"


def test_same_purchase_uses_different_company_rules():
    a = policy.evaluate_purchase(1, 5000, SAMPLE_POLICY_A)
    b = policy.evaluate_purchase(1, 5000, SAMPLE_POLICY_B)

    assert a["required_role"] != b["required_role"]


def test_missing_policy_is_rejected():
    with pytest.raises(policy.PolicyError):
        policy.evaluate_purchase(1, 1000, None)


def test_wrong_approver_is_rejected():
    requirement = {"required_role": "director"}

    with pytest.raises(policy.PolicyError):
        policy.validate_business_approval(
            requirement, "supervisor"
        )


def test_correct_approver_is_accepted():
    requirement = {"required_role": "director"}

    result = policy.validate_business_approval(
        requirement, "director"
    )

    assert result["approved"] is True


def test_direct_purchase_order_execution_is_blocked():
    result = tools.run_tool(
        "create_purchase_order",
        {
            "item": "laptop",
            "quantity": 2,
            "unit_price": 1000
        }
    )

    assert "error" in result
    assert "approval" in result["error"].lower()


def test_policy_rejects_insufficient_quotes():
    with pytest.raises(policy.PolicyError):
        policy.evaluate_purchase(
            1,
            12000,
            SAMPLE_POLICY_B,
            vendor_quotes=[]
        )