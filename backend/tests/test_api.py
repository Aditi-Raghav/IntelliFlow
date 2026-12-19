
"""End-to-end API tests with a fake LLM and fake RAG."""

import base64
import pytest
from fastapi.testclient import TestClient

import agent
import llm
import db
from main import app
from policy import PolicyConfig, PolicyRule
from policy_store import policy_to_dict

client = TestClient(app)
client.headers["Authorization"] = "Basic {}".format(
    base64.b64encode(b"reviewer:reviewer-test-password").decode("ascii")
)

CHUNK = {
    "id": "policy-p1-c0",
    "text": "Purchases up to 10000 USD require manager approval.",
    "source": "policy.pdf",
    "page": 1
}


@pytest.fixture
def fake_ai(monkeypatch):
    def fake_chat_json(system, user, retries=1):
        if "planning assistant" in system:
            return {
                "reasoning": "Test purchase workflow",
                "steps": [
                    {
                        "type": "retrieve",
                        "query": "purchase policy"
                    },
                    {
                        "type": "tool",
                        "tool": "create_purchase_order",
                        "args": {
                            "item": "laptop",
                            "quantity": 2,
                            "unit_price": 1000
                        }
                    }
                ]
            }

        return {
            "summary": "Purchase order created.",
            "details": "Purchases up to 10000 USD require manager approval [1].",
            "citations": [1]
        }

    monkeypatch.setattr(agent.llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(agent.rag, "search", lambda q, k=4: [CHUNK])


def create_active_test_policy():
    """Create and activate a test policy through the real policy API."""

    config = PolicyConfig(
        policy_name="Test Purchase Policy",
        version="1.0",
        rules=[
            PolicyRule(
                rule_id="RULE-001",
                description="Purchases up to 10000 USD require manager approval.",
                field="total_amount",
                operator="less_than_or_equal",
                value=10000,
                required_role="manager",
                source="policy.pdf",
                page=1,
                vendor_quotes_required=0
            )
        ]
    )

    policy_id = db.create_policy(
        policy_name=config.policy_name,
        source_filename="policy.pdf",
        version=config.version,
        config=policy_to_dict(config)
    )

    response = client.post(
        "/policies/{}/review".format(policy_id),
        json={
            "approved": True,
            "review_notes": "Approved for API testing."
        }
    )

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["reviewed_by"] == "reviewer"

    return policy_id


def test_sensitive_action_waits_then_runs_after_approval(fake_ai):
    policy_id = create_active_test_policy()

    req_response = client.post(
        "/requests",
        json={
            "text": "Order 2 laptops",
            "policy_id": policy_id
        }
    )

    assert req_response.status_code == 200
    req = req_response.json()

    assert req["status"] == "pending_approval"
    assert req["tool_results"] == []

    # First approval: general human approval.
    approval_response = client.post(
        "/requests/{}/approve".format(req["id"]),
        json={"reason": "Reviewed the proposed purchase."}
    )

    assert approval_response.status_code == 200
    pending_business = approval_response.json()

    assert pending_business["status"] == "pending_business_approval"
    assert pending_business["tool_results"] == []
    assert pending_business["approval_records"][0]["stage"] == "agent_action"
    assert pending_business["approval_records"][0]["decision"] == "approved"
    assert pending_business["approval_records"][0]["approver_username"] == "reviewer"
    assert pending_business["approval_records"][0]["action"] == "create_purchase_order"
    assert pending_business["approval_records"][0]["arguments"]["item"] == "laptop"
    assert pending_business["approval_records"][0]["reason"] == "Reviewed the proposed purchase."
    assert pending_business["approval_records"][0]["created_at"]

    # Second approval: the required business role.
    business_response = client.post(
        "/requests/{}/business-approve".format(req["id"]),
        json={
            "approved": True,
            "reason": "Within the approved department budget."
        },
        auth=("manager", "manager-test-password")
    )

    assert business_response.status_code == 200
    done = business_response.json()

    assert done["status"] == "completed"
    assert done["tool_results"][0]["result"]["total_usd"] == 2000
    assert done["business_approval"]["status"] == "approved"
    assert done["business_approval"]["approver_role"] == "manager"
    assert done["business_approval"]["approver_username"] == "manager"
    assert done["approval_records"][1]["stage"] == "business"
    assert done["approval_records"][1]["decision"] == "approved"
    assert done["approval_records"][1]["approver_role"] == "manager"
    assert done["approval_records"][1]["approver_username"] == "manager"
    assert done["approval_records"][1]["reason"] == "Within the approved department budget."
    assert done["answer"]["citations"][0]["source"] == "policy.pdf"
    assert done["answer"]["citations"][0]["chunk_id"] == CHUNK["id"]
    assert done["answer"]["citations"][0]["snippet"] == CHUNK["text"]
    metrics = client.get("/metrics").json()
    assert metrics["completed"] == 1
    assert metrics["approval_rate"] == 1.0
    assert metrics["tool_success_rate"] == 1.0
    assert metrics["failure_rate"] == 0.0


def test_rejection_does_not_run_tool(fake_ai):
    policy_id = create_active_test_policy()

    req = client.post(
        "/requests",
        json={
            "text": "Order 2 laptops",
            "policy_id": policy_id
        }
    ).json()

    assert req["status"] == "pending_approval"

    rejected = client.post(
        "/requests/{}/reject".format(req["id"])
    )

    assert rejected.status_code == 200
    result = rejected.json()

    assert result["status"] == "rejected"
    assert result["tool_results"] == []
    assert result["approval_records"][0]["decision"] == "rejected"

    # A rejected request cannot be approved afterwards.
    second_attempt = client.post(
        "/requests/{}/approve".format(req["id"])
    )

    assert second_attempt.status_code == 400


def test_duplicate_generic_approval_is_rejected(fake_ai):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order 2 laptops", "policy_id": policy_id}).json()
    assert client.post("/requests/{}/approve".format(req["id"])).status_code == 200
    second = client.post("/requests/{}/approve".format(req["id"]))
    assert second.status_code == 400


def test_approval_identity_is_required_and_role_is_not_client_supplied(fake_ai):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={
        "text": "Order 2 laptops", "policy_id": policy_id
    }).json()

    unauthenticated = client.post(
        "/requests/{}/approve".format(req["id"]),
        auth=("reviewer", "wrong-password")
    )
    assert unauthenticated.status_code == 401
    assert client.get("/requests/{}".format(req["id"])).json()["status"] == "pending_approval"

    identity = client.get(
        "/auth/me", auth=("manager", "manager-test-password")
    )
    assert identity.json() == {"username": "manager", "role": "manager"}

    client.post("/requests/{}/approve".format(req["id"]))
    forged_role = client.post(
        "/requests/{}/business-approve".format(req["id"]),
        json={"approver_role": "manager", "approved": True},
        auth=("employee", "employee-test-password")
    )
    assert forged_role.status_code == 400
    assert client.get("/requests/{}".format(req["id"])).json()["status"] == "pending_business_approval"


def test_approval_fails_closed_when_accounts_are_not_configured(fake_ai, monkeypatch):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={
        "text": "Order 2 laptops", "policy_id": policy_id
    }).json()
    monkeypatch.setenv("APPROVER_USERS", "")

    response = client.post("/requests/{}/approve".format(req["id"]))
    assert response.status_code == 503
    assert db.get_request(req["id"])["status"] == "pending_approval"


def test_workspace_request_and_data_routes_require_sign_in(fake_ai):
    assert client.get("/requests", auth=("reviewer", "wrong-password")).status_code == 401
    assert client.get("/documents", auth=("reviewer", "wrong-password")).status_code == 401
    assert client.post(
        "/requests", json={"text": "This must not reach the LLM."},
        auth=("reviewer", "wrong-password")
    ).status_code == 401
    assert client.get("/health", auth=("reviewer", "wrong-password")).status_code == 200


def test_approval_identity_columns_migrate_existing_database(tmp_path, monkeypatch):
    import sqlite3

    database_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(str(database_path))
    connection.executescript("""
        CREATE TABLE approvals (
            id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL,
            stage TEXT NOT NULL, action_index INTEGER NOT NULL,
            action TEXT NOT NULL, description TEXT NOT NULL,
            arguments TEXT NOT NULL, decision TEXT NOT NULL,
            approver_role TEXT, reason TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE policies (
            id INTEGER PRIMARY KEY, policy_name TEXT NOT NULL,
            source_filename TEXT NOT NULL, version TEXT NOT NULL,
            config TEXT NOT NULL, status TEXT NOT NULL, review_notes TEXT,
            created_at TEXT NOT NULL, reviewed_at TEXT
        );
    """)
    connection.close()
    monkeypatch.setenv("DB_PATH", str(database_path))

    with db.conn() as migrated:
        approval_columns = {row["name"] for row in migrated.execute(
            "PRAGMA table_info(approvals)"
        )}
        policy_columns = {row["name"] for row in migrated.execute(
            "PRAGMA table_info(policies)"
        )}

    assert "approver_username" in approval_columns
    assert "reviewed_by" in policy_columns


def test_wrong_role_keeps_business_approval_pending(fake_ai):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order 2 laptops", "policy_id": policy_id}).json()
    client.post("/requests/{}/approve".format(req["id"]))
    wrong = client.post("/requests/{}/business-approve".format(req["id"]),
                        json={"approver_role": "manager", "approved": True},
                        auth=("employee", "employee-test-password"))
    assert wrong.status_code == 400
    still_pending = client.get("/requests/{}".format(req["id"])).json()
    assert still_pending["status"] == "pending_business_approval"
    assert still_pending["tool_results"] == []


def test_duplicate_business_approval_is_rejected(fake_ai):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order 2 laptops", "policy_id": policy_id}).json()
    client.post("/requests/{}/approve".format(req["id"]))
    path = "/requests/{}/business-approve".format(req["id"])
    assert client.post(path, json={"approved": True},
                       auth=("manager", "manager-test-password")).status_code == 200
    second = client.post(path, json={"approved": True},
                         auth=("manager", "manager-test-password"))
    assert second.status_code == 400


def test_business_rejection_is_recorded(fake_ai):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order 2 laptops", "policy_id": policy_id}).json()
    client.post("/requests/{}/approve".format(req["id"]))
    result = client.post(
        "/requests/{}/business-approve".format(req["id"]),
        json={"approved": False, "reason": "Budget review declined."}
    ).json()
    assert result["status"] == "rejected"
    assert result["approval_records"][-1]["stage"] == "business"
    assert result["approval_records"][-1]["decision"] == "rejected"
    assert result["approval_records"][-1]["reason"] == "Budget review declined."


def test_mixed_purchase_and_email_plan_is_rejected_before_sensitive_execution(fake_ai, monkeypatch):
    def mixed_plan(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "mixed", "steps": [
                {"type": "tool", "tool": "create_purchase_order",
                 "args": {"item": "laptop", "quantity": 1, "unit_price": 1000}},
                {"type": "tool", "tool": "send_email",
                 "args": {"to": "buyer@example.com", "subject": "Order", "body": "Please order"}}
            ]}
        return {"summary": "done", "details": "", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", mixed_plan)
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order and notify", "policy_id": policy_id}).json()
    assert req["status"] == "rejected"
    assert req["tool_results"] == []
    assert req["pending_steps"] == []
    assert "Mixed" in req["error"]


@pytest.mark.parametrize("args", [
    {"employee_name": "Alice", "unexpected": True},
    {"employee_name": ""},
    {"employee_name": 12},
])
def test_malformed_tool_args_fail_without_execution(fake_ai, monkeypatch, args):
    def malformed_plan(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "bad args", "steps": [
                {"type": "tool", "tool": "get_leave_balance", "args": args}
            ]}
        return {"summary": "should not happen", "details": "", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", malformed_plan)
    req = client.post("/requests", json={"text": "Get leave balance"}).json()
    assert req["status"] == "failed"
    assert req["tool_results"] == []


def test_malformed_tool_plan_fails_closed(fake_ai, monkeypatch):
    monkeypatch.setattr(agent.llm, "chat_json", lambda *a, **k: {"steps": "not a list"})
    req = client.post("/requests", json={"text": "Do something"}).json()
    assert req["status"] == "failed"
    assert req["pending_steps"] == []


def test_tool_failure_does_not_mark_request_completed(fake_ai, monkeypatch):
    def one_safe_tool(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "safe", "steps": [
                {"type": "tool", "tool": "get_leave_balance", "args": {"employee_name": "Alice"}}
            ]}
        return {"summary": "should not happen", "details": "", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", one_safe_tool)
    monkeypatch.setattr(agent.tools, "run_tool", lambda name, args: {"error": "backend unavailable"})
    req = client.post("/requests", json={"text": "Get leave balance"}).json()
    assert req["status"] == "failed"
    assert req["error_category"] == "tool_execution_failure"
    assert req["tool_results"][0]["result"]["error"] == "backend unavailable"
    assert req["answer"] is None


def test_purchase_execution_failure_is_audited_and_not_completed(fake_ai, monkeypatch):
    policy_id = create_active_test_policy()
    req = client.post("/requests", json={"text": "Order 2 laptops", "policy_id": policy_id}).json()
    client.post("/requests/{}/approve".format(req["id"]))
    monkeypatch.setattr(agent.tools, "execute_approved_purchase_order",
                        lambda **kwargs: {"error": "purchase service unavailable"})
    result = client.post("/requests/{}/business-approve".format(req["id"]),
                         json={"approved": True},
                         auth=("manager", "manager-test-password")).json()
    assert result["status"] == "failed"
    assert result["tool_results"][0]["result"]["error"] == "purchase service unavailable"
    assert result["business_approval"]["status"] == "failed"


def test_nonsensitive_workflow_completes_normally(fake_ai, monkeypatch):
    def safe_plan(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "safe", "steps": [
                {"type": "tool", "tool": "get_leave_balance", "args": {"employee_name": "Alice"}}
            ]}
        return {"summary": "Alice has leave remaining.", "details": "Alice has 12 days.", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", safe_plan)
    req = client.post("/requests", json={"text": "Get leave balance"}).json()
    assert req["status"] == "completed"
    assert req["tool_results"][0]["result"]["remaining_days"] == 12


def test_real_external_exchange_rate_tool_runs_in_workflow(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"date": "2026-12-18", "base": "USD", "quote": "EUR", "rate": 0.92}

    def planned_workflow(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "Look up the reference rate", "steps": [
                {"type": "tool", "tool": "get_exchange_rate",
                 "args": {"from_currency": "USD", "to_currency": "EUR"}}
            ]}
        return {"summary": "USD to EUR rate: 0.92 on 2026-12-18.",
                "details": "Source: Frankfurter reference rates.", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", planned_workflow)
    monkeypatch.setattr(agent.tools.requests, "get", lambda *args, **kwargs: Response())
    response = client.post("/requests", json={"text": "Get the USD to EUR exchange rate."})

    assert response.status_code == 200
    request = response.json()
    assert request["status"] == "completed"
    assert request["tool_results"][0]["tool"] == "get_exchange_rate"
    assert request["tool_results"][0]["result"]["rate"] == 0.92
    assert request["tool_results"][0]["result"]["date"] == "2026-12-18"


def test_missing_retrieval_evidence_returns_clear_fallback(fake_ai, monkeypatch):
    monkeypatch.setattr(agent.rag, "search", lambda q, k=4: [])
    def retrieval_only(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "search only", "steps": [
                {"type": "retrieve", "query": user}
            ]}
        return {"summary": "Unsupported claim 999.", "details": "", "citations": []}

    monkeypatch.setattr(agent.llm, "chat_json", retrieval_only)
    req = client.post("/requests", json={"text": "What is our purchasing policy?"}).json()
    assert req["status"] == "completed"
    assert req["answer"]["summary"] == "I couldn't find sufficient evidence in the uploaded documents."
    assert req["answer"]["citations"] == []
    assert req["answer"]["hallucination_check"]["status"] == "unsupported"


def test_llm_failure_marks_request_failed(monkeypatch):
    def broken(system, user, retries=1):
        raise llm.LLMError("boom")

    monkeypatch.setattr(agent.llm, "chat_json", broken)
    monkeypatch.setattr(agent.rag, "search", lambda q, k=4: [])

    req = client.post(
        "/requests",
        json={"text": "hello"}
    ).json()

    assert req["status"] == "failed"


def test_health_endpoint_checks_database():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_endpoint_reports_database_unavailable(monkeypatch):
    def database_error():
        raise RuntimeError("database down")

    monkeypatch.setattr(db, "conn", database_error)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"


def test_new_request_input_has_a_length_limit():
    response = client.post("/requests", json={"text": "x" * 10001})
    assert response.status_code == 422


def test_retrieval_failure_is_logged_as_a_category(monkeypatch):
    def retrieval_only(system, user, retries=1):
        if "planning assistant" in system:
            return {"reasoning": "search only", "steps": [
                {"type": "retrieve", "query": user}
            ]}
        return {"summary": "Unsupported.", "details": "", "citations": []}

    def broken_search(query, k=4):
        raise RuntimeError("index unavailable")

    monkeypatch.setattr(agent.llm, "chat_json", retrieval_only)
    monkeypatch.setattr(agent.rag, "search", broken_search)
    req = client.post("/requests", json={"text": "Find policy evidence"}).json()
    assert req["status"] == "completed"
    assert req["answer"]["hallucination_check"]["status"] == "unsupported"
    assert any(log["category"] == "retrieval_failure" for log in req["logs"])
