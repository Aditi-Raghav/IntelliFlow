
from policy import PolicyConfig, PolicyRule

SAMPLE_POLICY_B = PolicyConfig(
    policy_name="Sample Company B Procurement Policy",
    rules=[
        PolicyRule(
            rule_id="B1",
            description="Purchases up to 10000",
            field="total_amount",
            operator="less_than_or_equal",
            value=10000,
            required_role="manager",
            source="sample_b",
            page=2
        ),
        PolicyRule(
            rule_id="B2",
            description="Purchases above 10000",
            field="total_amount",
            operator="greater_than",
            value=10000,
            required_role="executive",
            source="sample_b",
            page=2,
            vendor_quotes_required=2
        )
    ]
)