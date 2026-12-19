
"""Agent workflow: planning, retrieval, policy checks and human approvals."""

import time
import sqlite3

import db
import llm
import rag
import tools
import policy

from policy_store import policy_from_dict
from evaluation import check_answer


PLAN_SYSTEM = """You are a planning assistant for an enterprise workflow system.
Break the business request into at most 5 steps.

Step types:
{"type": "retrieve", "query": "search text"}
{"type": "tool", "tool": "tool_name", "args": {...}}

Only use these tools:
"""

PLAN_FORMAT = '\nReply ONLY with JSON: {"reasoning": "one sentence", "steps": [...]}'

ANSWER_SYSTEM = """You write the final answer to a business request.
Use ONLY the numbered SOURCES and TOOL RESULTS below.
Never invent facts or numbers.
If information is missing, say so.
Cite only numbered SOURCES, using their existing numbers. Never assign a citation number to a TOOL RESULT; describe successful tool results directly without a citation.
Keep the answer concise and avoid repeating the same fact.
Reply ONLY with JSON:
{"summary": "one sentence", "details": "short explanation with source citations", "citations": [source numbers used]}"""


def log(rid, message, level="info", category=None):
    db.add_log(rid, message, level, category)


def _error_category(error, fallback="workflow_failure"):
    if isinstance(error, llm.LLMError):
        return error.category
    if isinstance(error, sqlite3.Error):
        return "database_failure"
    if isinstance(error, policy.PolicyError):
        return "policy_failure"
    if isinstance(error, RuntimeError):
        return "tool_execution_failure"
    return fallback


def _approval_records(
    stage, steps, decision, reason="", approver_role=None,
    approver_username=None
):
    reason = reason.strip()[:2000] if isinstance(reason, str) else ""
    records = []
    for index, step in enumerate(steps, 1):
        tool_name = step.get("tool", "unknown")
        definition = tools.TOOLS.get(tool_name, {})
        arguments = step.get("args", {})
        records.append({
            "stage": stage,
            "action_index": index,
            "action": tool_name,
            "description": definition.get("description", "Sensitive action"),
            "arguments": arguments if isinstance(arguments, dict) else {},
            "decision": decision,
            "approver_username": approver_username,
            "approver_role": approver_role,
            "reason": reason
        })
    return records


def clean_steps(rid, steps):
    if not isinstance(steps, list) or not steps or len(steps) > 5:
        raise ValueError("Plan steps must be a non-empty list of at most five steps.")
    good = []

    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("Every plan step must be an object.")

        if (
            step.get("type") == "retrieve"
            and isinstance(step.get("query"), str)
            and bool(step["query"].strip())
        ):
            good.append({
                "type": "retrieve",
                "query": step["query"]
            })

        elif (
            step.get("type") == "tool"
            and step.get("tool") in tools.TOOLS
        ):
            tools.validate_tool_args(step["tool"], step.get("args"))
            good.append({
                "type": "tool",
                "tool": step["tool"],
                "args": step["args"]
            })

        else:
            log(rid, "Rejected invalid plan step.", "warning")
            raise ValueError("Plan contains an invalid step.")

    return good


def make_plan(rid, text):
    try:
        raw = llm.chat_json(
            PLAN_SYSTEM + tools.describe_tools() + PLAN_FORMAT,
            text
        )

        if not isinstance(raw, dict):
            raise ValueError("Planning response must be a JSON object.")
        steps = clean_steps(rid, raw.get("steps"))

        if steps:
            return {
                "reasoning": raw.get("reasoning", ""),
                "steps": steps
            }

    except llm.LLMError as e:
        log(rid, "Planning failed: {}".format(e), "error", e.category)
    except (ValueError, TypeError, AttributeError) as e:
        log(rid, "Invalid tool plan: {}".format(e), "error", "invalid_plan")
        raise

    log(rid, "Using fallback plan: search documents only", "warning")

    return {
        "reasoning": "Fallback plan",
        "steps": [{"type": "retrieve", "query": text}]
    }


def validate_purchase_step(step, selected_policy):
    if selected_policy is None:
        raise policy.PolicyError(
            "Purchase cannot proceed without an active company policy."
        )

    args = step.get("args", {})

    return policy.evaluate_purchase(
        quantity=args.get("quantity"),
        unit_price=args.get("unit_price"),
        policy=selected_policy,
        vendor_quotes=args.get("vendor_quotes", [])
    )


def run_step(rid, step, context, results):
    """Execute safe steps only. Purchase orders are never run here."""

    if step["type"] == "retrieve":
        try:
            known = {item["id"] for item in context}
            found = [
                item for item in rag.search(step["query"])
                if item["id"] not in known
            ]
            context.extend(found)
            log(rid, "Retrieved {} chunks".format(len(found)))

        except Exception as e:
            log(rid, "Retrieval failed: {}".format(e), "error", "retrieval_failure")

        return

    tool_name = step["tool"]

    if tool_name == "create_purchase_order":
        raise ValueError(
            "Purchase orders must use the business approval pathway."
        )

    tools.validate_tool_args(tool_name, step["args"])
    result = tools.run_tool(tool_name, step["args"])

    results.append({
        "tool": tool_name,
        "args": step["args"],
        "result": result
    })

    if isinstance(result, dict) and "error" in result:
        log(rid, "Tool {} failed: {}".format(tool_name, result), "error", "tool_execution_failure")
        raise RuntimeError("Tool {} failed: {}".format(tool_name, result["error"]))
    else:
        log(rid, "Ran tool {} successfully".format(tool_name))


def finish(rid, text, context, results, t0, prev_ms=0):
    try:
        sources = "\n".join(
            "[{}] ({}, page {}) {}".format(
                i, item["source"], item["page"], item["text"]
            )
            for i, item in enumerate(context, 1)
        )

        prompt = (
            "REQUEST: {}\n\nSOURCES:\n{}\n\nTOOL RESULTS:\n{}".format(
                text, sources or "(none)", results or "(none)"
            )
        )

        raw = llm.chat_json(ANSWER_SYSTEM, prompt)

        has_tool_evidence = any(
            isinstance(item, dict)
            and item.get("result") is not None
            and not (isinstance(item.get("result"), dict)
                     and "error" in item["result"])
            for item in results
        )
        if not context and not has_tool_evidence:
            raw = {
                "summary": "I couldn't find sufficient evidence in the uploaded documents.",
                "details": "",
                "citations": []
            }

        cited = [
            i for i in raw.get("citations", [])
            if isinstance(i, int) and not isinstance(i, bool)
        ]

        check = check_answer(
            "{} {}".format(
                raw.get("summary", ""),
                raw.get("details", "")
            ),
            cited,
            context,
            results
        )

        answer = {
            "summary": raw.get("summary", ""),
            "details": raw.get("details", ""),
            "citations": [
                {
                    "id": i,
                    "chunk_id": context[i - 1].get("id"),
                    "source": context[i - 1]["source"],
                    "page": context[i - 1]["page"],
                    "snippet": context[i - 1]["text"],
                    "relevance": context[i - 1].get("relevance")
                }
                for i in cited
                if 1 <= i <= len(context)
            ],
            "hallucination_check": check
        }

        metrics = {
            "latency_ms": int(
                prev_ms + (time.time() - t0) * 1000
            ),
            "retrieved_chunks": len(context),
            "tools_called": len(results),
            "grounding_score": check["grounding_score"],
            "retrieval_relevance": check["retrieval_relevance"],
            "flagged": check["flagged"]
        }

        db.update_request(
            rid,
            answer=answer,
            metrics=metrics,
            status="completed"
        )

        log(
            rid,
            "Completed" + (
                " (answer flagged by grounding checks)"
                if check["flagged"] else ""
            )
        )

    except Exception as e:
        category = _error_category(e, "answer_generation_failure")
        db.update_request(
            rid,
            status="failed",
            error=str(e),
            error_category=category
        )
        log(rid, "Failed to write answer: {}".format(e), "error", category)


def start_request(text, policy_id=None):
    """Create a request, select its policy and run safe steps."""

    t0 = time.time()
    rid = db.create_request(text)

    selected_policy = None
    stored = None

    if policy_id is not None:
        stored = db.get_active_policy(policy_id)

        if not stored:
            db.update_request(
                rid,
                status="failed",
                error="Selected policy is not active.",
                error_category="policy_failure"
            )
            return rid

    else:
        active = db.list_policies("active")

        if len(active) == 1:
            stored = active[0]
            policy_id = stored["id"]

        elif len(active) > 1:
            db.update_request(
                rid,
                status="failed",
                error="Multiple active policies exist. Select a policy explicitly.",
                error_category="policy_failure"
            )
            return rid

    if stored:
        try:
            selected_policy = policy_from_dict(stored["config"])
        except Exception as e:
            db.update_request(
                rid,
                status="failed",
                error="Stored policy is invalid: {}".format(e),
                error_category="policy_failure"
            )
            return rid

    snapshot = None

    if selected_policy:
        snapshot = {
            "policy_name": selected_policy.policy_name,
            "version": selected_policy.version,
            "config": stored["config"]
        }

    db.update_request(
        rid,
        policy_id=policy_id,
        policy_snapshot=snapshot
    )

    try:
        plan = make_plan(rid, text)
        db.update_request(rid, plan=plan)

        context = []
        results = []
        pending = []

        for step in plan["steps"]:

            if (
                step["type"] == "tool"
                and step["tool"] == "create_purchase_order"
            ):
                requirement = validate_purchase_step(
                    step, selected_policy
                )

                step["policy_requirement"] = requirement
                pending.append(step)
                continue

            if (
                step["type"] == "tool"
                and tools.TOOLS[step["tool"]]["sensitive"]
            ):
                pending.append(step)
                continue

            run_step(rid, step, context, results)

        sensitive_names = [step["tool"] for step in pending]
        if "create_purchase_order" in sensitive_names and len(sensitive_names) > 1:
            db.update_request(
                rid, context=context, tool_results=results, pending_steps=[],
                status="rejected",
                error_category="unsupported_mixed_sensitive_actions",
                error="Mixed purchase orders and other sensitive actions are not supported."
            )
            log(rid, "Rejected unsupported mixed sensitive action plan; no sensitive actions executed.", "warning")
            return rid

        if pending:
            db.update_request(
                rid,
                context=context,
                tool_results=results,
                pending_steps=pending,
                metrics={
                    "latency_ms": int((time.time() - t0) * 1000)
                },
                status="pending_approval"
            )

            log(
                rid,
                "Waiting for human approval of {} sensitive action(s)".format(
                    len(pending)
                ),
                "warning"
            )

        else:
            db.update_request(
                rid,
                context=context,
                tool_results=results
            )

            finish(rid, text, context, results, t0)

    except Exception as e:
        db.update_request(
            rid,
            context=locals().get("context", []),
            tool_results=locals().get("results", []),
            pending_steps=[],
            status="failed",
            error=str(e),
            error_category=_error_category(e, "invalid_plan")
        )
        log(rid, "Request failed: {}".format(e), "error", _error_category(e, "invalid_plan"))

    return rid


def decide(
    rid, approved, reason="", approver_role=None, approver_username=None
):
    """First approval stage: generic human approval."""

    req = db.get_request(rid)

    if req is None:
        raise LookupError("Request not found")

    if req["status"] != "pending_approval":
        raise ValueError(
            "Request is not waiting for human approval."
        )

    if not approved:
        pending = req.get("pending_steps") or []
        records = _approval_records(
            "agent_action", pending, "rejected", reason,
            approver_role, approver_username
        )
        if not db.transition_request(
            rid, "pending_approval", "rejected",
            approval_records=records, pending_steps=[],
            error_category="approval_rejected"
        ):
            raise ValueError("Request approval has already been used.")
        log(rid, "Request rejected. Sensitive actions not executed.", "warning", "approval_rejected")
        return

    pending = req.get("pending_steps") or []
    records = _approval_records(
        "agent_action", pending, "approved", reason,
        approver_role, approver_username
    )
    if not db.transition_request(
        rid, "pending_approval", "executing_approval",
        approval_records=records
    ):
        raise ValueError("Request approval has already been used.")

    context = req.get("context") or []
    results = req.get("tool_results") or []
    business_pending = []
    other_pending = []

    for step in req.get("pending_steps") or []:
        if step.get("tool") == "create_purchase_order":
            business_pending.append(step)
        else:
            other_pending.append(step)

    t0 = time.time()

    try:
        for step in other_pending:
            run_step(rid, step, context, results)

        if business_pending:
            if not req.get("policy_snapshot"):
                raise policy.PolicyError(
                    "Purchase approval requires a stored policy snapshot."
                )

            requirement = business_pending[0].get(
                "policy_requirement"
            )

            if not requirement:
                raise policy.PolicyError(
                    "Purchase approval requirement is missing."
                )

            db.update_request(
                rid,
                context=context,
                tool_results=results,
                pending_steps=business_pending,
                business_approval={
                    "status": "pending",
                    "requirement": requirement,
                    "approver_role": None
                },
                status="pending_business_approval"
            )

            log(
                rid,
                "Waiting for business approval from: {}".format(
                    requirement["required_role"]
                ),
                "warning"
            )
            return

        db.update_request(
            rid,
            context=context,
            tool_results=results,
            pending_steps=[]
        )

        finish(
            rid,
            req["text"],
            context,
            results,
            t0,
            prev_ms=(req.get("metrics") or {}).get("latency_ms", 0)
        )

    except Exception as e:
        category = (
            "missing_business_approval"
            if business_pending and isinstance(e, policy.PolicyError)
            else _error_category(e, "approval_execution_failure")
        )
        db.update_request(
            rid,
            context=context,
            tool_results=results,
            pending_steps=[],
            status="failed",
            error=str(e),
            error_category=category
        )
        log(rid, "Approval execution failed: {}".format(e), "error", category)


def approve_business(
    rid, approver_role, approved=True, reason="", approver_username=None
):
    """Second approval stage: validate the policy-required business role."""

    req = db.get_request(rid)

    if req is None:
        raise LookupError("Request not found")

    if req["status"] != "pending_business_approval":
        raise ValueError(
            "Request is not waiting for business approval."
        )

    approval = req.get("business_approval") or {}

    if approval.get("status") != "pending":
        raise ValueError("Business approval is not pending.")

    if not approved:
        approval["status"] = "rejected"
        approval["approver_role"] = approver_role
        approval["approver_username"] = approver_username
        records = _approval_records(
            "business", req.get("pending_steps") or [], "rejected",
            reason, approver_role, approver_username
        )
        if not db.transition_request(
            rid, "pending_business_approval", "rejected",
            approval_records=records,
            business_approval=approval,
            pending_steps=[],
            error_category="approval_rejected"
        ):
            raise ValueError("Business approval has already been used.")

        log(rid, "Business approval rejected.", "warning", "approval_rejected")
        return

    requirement = approval.get("requirement")

    try:
        policy.validate_business_approval(
            requirement,
            approver_role
        )
    except policy.PolicyError as e:
        log(
            rid,
            "Business approval denied for {} (role {}): {}".format(
                approver_username or "unknown approver", approver_role, e
            ),
            "warning", "unauthorized_business_approval"
        )
        raise ValueError(str(e))

    pending = req.get("pending_steps") or []

    # Validate all pending steps before executing any purchase.
    if not pending or any(
        step.get("tool") != "create_purchase_order"
        for step in pending
    ):
        raise ValueError("Unexpected action in business approval queue.")

    if len(pending) != 1:
        raise ValueError(
            "Multiple purchase orders in one approval request are not supported yet."
        )

    step = pending[0]
    args = step.get("args", {})
    try:
        tools.validate_tool_args("create_purchase_order", args)
    except ValueError as e:
        raise ValueError("Invalid purchase approval queue: {}".format(e))

    records = _approval_records(
        "business", pending, "approved", reason, approver_role,
        approver_username
    )
    if not db.transition_request(
        rid, "pending_business_approval", "executing_business_approval",
        approval_records=records
    ):
        raise ValueError("Business approval has already been used.")

    result = tools.execute_approved_purchase_order(
        args=args,
        requirement=requirement,
        approver_role=approver_role
    )

    if not isinstance(result, dict) or "error" in result:
        approval["status"] = "failed"
        approval["approver_role"] = approver_role
        approval["approver_username"] = approver_username
        results = req.get("tool_results") or []
        results.append({
            "tool": "create_purchase_order",
            "args": args,
            "result": result
        })
        db.update_request(
            rid,
            business_approval=approval,
            tool_results=results,
            pending_steps=[],
            status="failed",
            error=str(result),
            error_category="tool_execution_failure"
        )
        log(rid, "Purchase order execution failed: {}".format(result), "error", "tool_execution_failure")
        return

    context = req.get("context") or []
    results = req.get("tool_results") or []

    results.append({
        "tool": "create_purchase_order",
        "args": args,
        "result": result
    })

    approval["status"] = "approved"
    approval["approver_role"] = approver_role
    approval["approver_username"] = approver_username

    db.update_request(
        rid,
        business_approval=approval,
        context=context,
        tool_results=results,
        pending_steps=[]
    )

    log(rid, "Business approval validated. Purchase order executed.")

    finish(
        rid,
        req["text"],
        context,
        results,
        time.time(),
        prev_ms=(req.get("metrics") or {}).get("latency_ms", 0)
    )
