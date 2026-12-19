"""Deterministic grounding and citation checks (useful signals, not proof)."""

import json
import re

_STOP_WORDS = {
    "about", "after", "again", "also", "and", "are", "because", "been",
    "before", "being", "between", "both", "could", "does", "each", "for",
    "from", "had", "has", "have", "here", "into", "just", "more", "most",
    "other", "over", "same", "should", "some", "such", "than", "that",
    "their", "them", "then", "there", "these", "they", "this", "those",
    "through", "under", "very", "was", "were", "what", "when", "where",
    "which", "while", "will", "with", "would", "your", "from", "each",
}


def _terms(text):
    return {
        word for word in re.findall(r"[a-z]{3,}", str(text).lower())
        if word not in _STOP_WORDS
    }


def _numbers(text):
    normalized = re.sub(r"(?<=\d),(?=\d)", "", str(text))
    return set(re.findall(r"\d+(?:\.\d+)?", normalized))


def _tool_evidence(tool_results):
    values = []
    for item in tool_results or []:
        if not isinstance(item, dict):
            continue
        result = item.get("result")
        if isinstance(result, dict) and "error" in result:
            continue
        if result is not None:
            tool_name = str(item.get("tool", "")).replace("_", " ")
            if tool_name:
                values.append(tool_name)
            if tool_name == "create purchase order":
                values.append("purchase order created")
            values.append(json.dumps(result, sort_keys=True, default=str))
    return " ".join(values)


def check_answer(answer_text, citation_ids, context, tool_results):
    """Assess citations and overlap against the evidence available to the run."""
    context = context or []
    tool_text = _tool_evidence(tool_results)
    answer = re.sub(r"\[\d+\]", " ", str(answer_text)).lower()
    answer_terms = _terms(answer)
    issues = []

    invalid_ids = [
        value for value in citation_ids
        if isinstance(value, bool) or not isinstance(value, int)
    ]
    if invalid_ids:
        issues.append("Invalid citation identifier.")

    valid_ids = [
        value for value in citation_ids
        if isinstance(value, int) and not isinstance(value, bool)
    ]
    if len(valid_ids) != len(set(valid_ids)):
        issues.append("Duplicate citation identifiers.")

    bad_ids = [value for value in valid_ids if not 1 <= value <= len(context)]
    if bad_ids:
        issues.append("Cites non-existent sources: {}".format(bad_ids))

    if context and not valid_ids:
        issues.append("Answer has no citations")

    valid_source_ids = [
        value for value in valid_ids if 1 <= value <= len(context)
    ]
    if valid_source_ids:
        cited_text = " ".join(str(context[value - 1].get("text", ""))
                              for value in valid_source_ids)
    else:
        cited_text = " ".join(str(item.get("text", "")) for item in context
                              if isinstance(item, dict))

    evidence = "{} {}".format(cited_text, tool_text).strip()
    evidence_terms = _terms(evidence)
    if not evidence_terms:
        issues.append("No supporting evidence was available.")

    citation_relevance = {}
    for value in valid_source_ids:
        passage_terms = _terms(context[value - 1].get("text", ""))
        score = (len(answer_terms & passage_terms) / len(answer_terms)
                 if answer_terms else 1.0)
        citation_relevance[value] = round(score, 2)
        if answer_terms and score < 0.12:
            issues.append("Citation [{}] has low passage relevance.".format(value))

    unsupported_numbers = sorted(_numbers(answer) - _numbers(evidence))
    if unsupported_numbers:
        issues.append(
            "Numbers not found in cited evidence or tool results: {}".format(
                unsupported_numbers
            )
        )

    grounding = (
        len(answer_terms & evidence_terms) / len(answer_terms)
        if answer_terms else (1.0 if evidence_terms else 0.0)
    )
    retrieval_values = [
        item.get("relevance") for item in context
        if isinstance(item, dict)
        and isinstance(item.get("relevance"), (int, float))
        and not isinstance(item.get("relevance"), bool)
    ]
    retrieval_relevance = (
        round(sum(retrieval_values) / len(retrieval_values), 2)
        if retrieval_values else None
    )

    if not evidence_terms or grounding < 0.25:
        status = "unsupported"
    elif issues or grounding < 0.65:
        status = "partially_grounded"
    else:
        status = "grounded"

    return {
        "status": status,
        "grounding_score": round(grounding, 2),
        "retrieval_relevance": retrieval_relevance,
        "citation_relevance": citation_relevance,
        "issues": issues,
        "flagged": status != "grounded"
    }
