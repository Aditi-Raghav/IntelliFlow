import tools
from evaluation import check_answer


def test_leave_balance():
    assert tools.run_tool("get_leave_balance", {"employee_name": "Alice"})["remaining_days"] == 12


def test_unknown_tool_and_bad_args_return_errors():
    assert "error" in tools.run_tool("nope", {})
    assert "error" in tools.run_tool("get_sales_summary", {"wrong": 1})


def test_exchange_rate_tool_uses_frankfurter_and_returns_dated_rate(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"date": "2026-12-18", "base": "USD", "quote": "EUR", "rate": 0.92}

    calls = []
    def fake_get(url, timeout):
        calls.append((url, timeout))
        return Response()

    monkeypatch.setattr(tools.requests, "get", fake_get)
    result = tools.run_tool("get_exchange_rate", {
        "from_currency": "usd", "to_currency": "eur"
    })

    assert result == {
        "base": "USD", "quote": "EUR", "rate": 0.92,
        "date": "2026-12-18", "source": "Frankfurter reference rates"
    }
    assert calls == [("https://api.frankfurter.dev/v2/rate/usd/eur", 10)]


def test_exchange_rate_tool_rejects_invalid_currency_codes():
    assert "error" in tools.run_tool("get_exchange_rate", {
        "from_currency": "US", "to_currency": "EUR"
    })


def test_exchange_rate_tool_surfaces_api_errors(monkeypatch):
    class Response:
        def raise_for_status(self):
            raise tools.requests.HTTPError("service unavailable")

    monkeypatch.setattr(tools.requests, "get", lambda *args, **kwargs: Response())
    result = tools.run_tool("get_exchange_rate", {
        "from_currency": "USD", "to_currency": "EUR"
    })
    assert "error" in result


def test_grounded_answer_passes():
    ctx = [{"text": "Employees get 20 days of paid annual leave per year."}]
    result = check_answer("Employees get 20 days of annual leave [1]", [1], ctx, [])
    assert not result["flagged"]


def test_invented_number_and_bad_citation_are_flagged():
    ctx = [{"text": "Employees get 20 days of paid annual leave per year."}]
    result = check_answer("Employees get 45 days of leave [3]", [3], ctx, [])
    assert result["flagged"] and len(result["issues"]) == 2


def test_irrelevant_citation_is_flagged_against_its_passage():
    ctx = [{"text": "Quarterly earnings rose after stock sales."}]
    result = check_answer("Employees have annual leave days [1]", [1], ctx, [])
    assert result["status"] == "unsupported"
    assert "Citation [1] has low passage relevance." in result["issues"]


def test_missing_evidence_is_explicitly_unsupported():
    result = check_answer("The policy allows 30 days.", [], [], [])
    assert result["status"] == "unsupported"
    assert result["retrieval_relevance"] is None
    assert "No supporting evidence was available." in result["issues"]


def test_grounding_result_includes_retrieval_relevance():
    ctx = [{
        "text": "Employees receive 20 days of annual leave.",
        "relevance": 0.88
    }]
    result = check_answer("Employees receive 20 days of annual leave [1]", [1], ctx, [])
    assert result["status"] == "grounded"
    assert result["retrieval_relevance"] == 0.88


def test_successful_purchase_tool_result_supports_purchase_claims():
    ctx = [{
        "text": "Purchases from $1,000 to $5,000 need department head approval.",
        "relevance": 0.56
    }]
    tool_results = [{
        "tool": "create_purchase_order",
        "result": {
            "po_number": "PO-123",
            "item": "laptop",
            "quantity": 2,
            "unit_price": 1000,
            "total_usd": 2000
        }
    }]
    answer = (
        "Department head approval is required [1]. The purchase order was "
        "created: laptop, quantity 2, unit price $1,000, total $2,000."
    )
    result = check_answer(answer, [1], ctx, tool_results)
    assert result["status"] == "grounded"
    assert not result["flagged"]
