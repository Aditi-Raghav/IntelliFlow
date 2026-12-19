
from policy import PolicyConfig, PolicyRule

SAMPLE_POLICY_A = PolicyConfig(
    policy_name="Sample Company A Procurement Policy",
    rules=[
        PolicyRule(
            rule_id="A1",
            description="Small purchases",
            field="total_amount",
            operator="less_than",
            value=2000,
            required_role="supervisor",
            source="sample_a",
            page=1
        ),
        PolicyRule(
            rule_id="A2",
            description="Larger purchases",
            field="total_amount",
            operator="greater_than_or_equal",
            value=2000,
            required_role="director",
            source="sample_a",
            page=1
        )
    ]
)