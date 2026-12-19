
"""
Extract structured policy rules from retrieved document passages.

The LLM extracts candidate rules. It does not approve or execute
business actions.
"""

import llm
from policy import PolicyConfig, PolicyRule, validate_policy, PolicyError


EXTRACTION_SYSTEM = """
You extract business rules from enterprise policy documents.

Only extract rules explicitly supported by the supplied text.
Never invent thresholds, roles, conditions, or requirements.

For purchase policies, extract rules involving total purchase amount,
approval roles, and vendor quote requirements where explicitly stated.

If information is ambiguous or incomplete, do not guess.
Return only valid JSON in this format:

{
  "policy_name": "string",
  "rules": [
    {
      "rule_id": "string",
      "description": "string",
      "field": "total_amount",
      "operator": "less_than | less_than_or_equal | greater_than | greater_than_or_equal | equal | between_inclusive",
      "value": "number or {min, max}",
      "required_role": "string or null",
      "vendor_quotes_required": 0,
      "source_id": "string",
      "page": 1
    }
  ],
  "unresolved_questions": []
}

Do not create a rule if the source does not support it.
"""


def extract_policy(context):
    if not context:
        raise PolicyError("No policy passages were provided.")

    passages = []

    for item in context:
        passages.append({
            "id": item["id"],
            "source": item["source"],
            "page": item["page"],
            "text": item["text"]
        })

    result = llm.chat_json(
        EXTRACTION_SYSTEM,
        str(passages)
    )

    if result.get("unresolved_questions"):
        raise PolicyError(
            "Policy extraction requires human review: "
            + str(result["unresolved_questions"])
        )

    source_lookup = {
        item["id"]: item for item in context
    }

    rules = []

    for item in result.get("rules", []):
        source_id = item.get("source_id")

        if source_id not in source_lookup:
            raise PolicyError(
                "Extracted rule references an unknown source."
            )

        source = source_lookup[source_id]

        if item.get("page") != source["page"]:
            raise PolicyError(
                "Extracted rule page does not match its source."
            )

        rules.append(
            PolicyRule(
                rule_id=item["rule_id"],
                description=item["description"],
                field=item["field"],
                operator=item["operator"],
                value=item["value"],
                required_role=item.get("required_role"),
                source=source_id,
                page=source["page"],
                vendor_quotes_required=item.get(
                    "vendor_quotes_required", 0
                )
            )
        )

    policy = PolicyConfig(
        policy_name=result.get("policy_name", ""),
        rules=rules
    )

    validate_policy(policy)

    return policy