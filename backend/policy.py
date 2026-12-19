
"""
Generic policy schema and deterministic policy evaluator.

Company-specific rules are supplied as configuration.
No business thresholds or approval roles are hardcoded here.
"""

from dataclasses import dataclass
from typing import Any, Optional


class PolicyError(Exception):
    """Raised when a policy or policy evaluation is invalid."""


@dataclass
class PolicyRule:
    rule_id: str
    description: str
    field: str
    operator: str
    value: Any
    required_role: Optional[str]
    source: str
    page: Optional[int] = None
    vendor_quotes_required: int = 0


@dataclass
class PolicyConfig:
    policy_name: str
    rules: list[PolicyRule]
    version: str = "1.0"


def validate_policy(policy: PolicyConfig):
    if not isinstance(policy, PolicyConfig):
        raise PolicyError("Invalid policy configuration.")

    if not policy.policy_name.strip():
        raise PolicyError("Policy name cannot be empty.")

    if not policy.rules:
        raise PolicyError("Policy contains no rules.")

    seen_ids = set()

    for rule in policy.rules:
        if not rule.rule_id or rule.rule_id in seen_ids:
            raise PolicyError("Missing or duplicate rule ID.")

        seen_ids.add(rule.rule_id)

        if not rule.source:
            raise PolicyError(
                f"Rule {rule.rule_id} has no source reference."
            )

        if rule.page is not None and rule.page < 1:
            raise PolicyError("Source page must be positive.")

        if rule.operator not in {
            "less_than",
            "less_than_or_equal",
            "greater_than",
            "greater_than_or_equal",
            "equal",
            "between_inclusive"
        }:
            raise PolicyError(
                f"Unsupported operator: {rule.operator}"
            )

        if rule.operator == "between_inclusive":
            if not isinstance(rule.value, dict):
                raise PolicyError("Range rule requires min and max.")

            if "min" not in rule.value or "max" not in rule.value:
                raise PolicyError("Range rule requires min and max.")

            if rule.value["min"] > rule.value["max"]:
                raise PolicyError("Invalid rule range.")

        if (
            isinstance(rule.vendor_quotes_required, bool)
            or not isinstance(rule.vendor_quotes_required, int)
            or rule.vendor_quotes_required < 0
        ):
            raise PolicyError("Invalid vendor quote requirement.")

    return True


def matches_rule(amount: float, rule: PolicyRule) -> bool:
    value = rule.value

    if rule.field != "total_amount":
        raise PolicyError(
            f"Unsupported evaluation field: {rule.field}"
        )

    if rule.operator == "less_than":
        return amount < value

    if rule.operator == "less_than_or_equal":
        return amount <= value

    if rule.operator == "greater_than":
        return amount > value

    if rule.operator == "greater_than_or_equal":
        return amount >= value

    if rule.operator == "equal":
        return amount == value

    if rule.operator == "between_inclusive":
        return value["min"] <= amount <= value["max"]

    return False


def evaluate_purchase(
    quantity: int,
    unit_price: float,
    policy: PolicyConfig,
    vendor_quotes=None
):
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise PolicyError("Quantity must be a positive integer.")

    if (
        isinstance(unit_price, bool)
        or not isinstance(unit_price, (int, float))
        or unit_price <= 0
    ):
        raise PolicyError("Unit price must be positive.")

    validate_policy(policy)

    total = quantity * unit_price
    quotes = vendor_quotes if vendor_quotes is not None else []

    if not isinstance(quotes, list):
        raise PolicyError("Vendor quotes must be a list.")

    matching_rules = [
        rule for rule in policy.rules
        if matches_rule(total, rule)
    ]

    if len(matching_rules) != 1:
        raise PolicyError(
            "Policy is ambiguous or does not cover this purchase amount."
        )

    rule = matching_rules[0]

    if len(quotes) < rule.vendor_quotes_required:
        raise PolicyError(
            "Insufficient vendor quotes for this purchase."
        )

    return {
        "policy_name": policy.policy_name,
        "policy_version": policy.version,
        "rule_id": rule.rule_id,
        "total_amount": round(total, 2),
        "required_role": rule.required_role,
        "vendor_quotes_required": rule.vendor_quotes_required,
        "vendor_quotes_provided": len(quotes),
        "source": rule.source,
        "page": rule.page
    }

def validate_business_approval(requirement, approver_role):
    if not isinstance(requirement, dict):
        raise PolicyError("Missing purchase approval requirement.")

    required_role = requirement.get("required_role")

    if not required_role:
        raise PolicyError("Policy does not specify an approval role.")

    if (not isinstance(approver_role, str)
            or approver_role.strip().casefold() != str(required_role).strip().casefold()):
        raise PolicyError(
            "Unauthorized approver. Required role: {}.".format(
                required_role
            )
        )

    return {
        "approved": True,
        "approver_role": approver_role,
        "required_role": required_role
    }
