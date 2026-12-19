
"""Convert policy objects to and from JSON-compatible dictionaries."""

from dataclasses import asdict
from policy import PolicyConfig, PolicyRule, validate_policy


def policy_to_dict(policy):
    validate_policy(policy)
    return asdict(policy)


def policy_from_dict(data):
    rules = [
        PolicyRule(**rule)
        for rule in data["rules"]
    ]

    policy = PolicyConfig(
        policy_name=data["policy_name"],
        rules=rules,
        version=data.get("version", "1.0")
    )

    validate_policy(policy)
    return policy