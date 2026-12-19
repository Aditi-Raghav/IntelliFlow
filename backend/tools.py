"""Business tools the agent may call.
Some examples use in-memory data; the exchange-rate tool calls Frankfurter.
Tools marked sensitive=True need human approval before they run."""
import time
import math
import re
import requests
import policy

EMPLOYEES = {"alice": {"annual": 20, "used": 8}, "bob": {"annual": 20, "used": 15}, "carol": {"annual": 25, "used": 3}}
SALES_Q3 = {"north": 120000, "south": 95000, "east": 143000, "west": 87000}


def get_leave_balance(employee_name):
    emp = EMPLOYEES.get(employee_name.strip().lower())
    if not emp:
        return {"error": f"Unknown employee '{employee_name}'"}
    return {"employee": employee_name, "annual_days": emp["annual"], "used_days": emp["used"],
            "remaining_days": emp["annual"] - emp["used"]}


def get_sales_summary(region):
    total = SALES_Q3.get(region.strip().lower())
    if total is None:
        return {"error": f"Unknown region '{region}'. Known: {', '.join(SALES_Q3)}"}
    return {"region": region, "quarter": "Q3", "revenue_usd": total}


def get_exchange_rate(from_currency, to_currency):
    """Fetch a dated reference rate from Frankfurter's public API."""
    base = from_currency.upper()
    quote = to_currency.upper()
    response = requests.get(
        "https://api.frankfurter.dev/v2/rate/{}/{}".format(base.lower(), quote.lower()),
        timeout=10
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Exchange-rate API returned an invalid response.")

    rate = data.get("rate")
    observed_date = data.get("date")
    if (isinstance(rate, bool) or not isinstance(rate, (int, float))
            or not math.isfinite(rate) or rate <= 0
            or not isinstance(observed_date, str) or not observed_date):
        raise ValueError("Exchange-rate API response is missing a valid rate or date.")

    return {
        "base": base,
        "quote": quote,
        "rate": rate,
        "date": observed_date,
        "source": "Frankfurter reference rates"
    }


def send_email(to, subject, body):
    return {"status": "sent (simulated)", "to": to, "subject": subject}  # no real email in the MVP


def _create_purchase_order(item, quantity, unit_price):
    return {"po_number": f"PO-{int(time.time())}", "item": item, "quantity": quantity,
            "unit_price": unit_price, "total_usd": quantity * unit_price}


TOOLS = {
    "get_leave_balance": {"fn": get_leave_balance, "sensitive": False, "args": ["employee_name"],
                          "description": "Get an employee's remaining annual leave days"},
    "get_sales_summary": {"fn": get_sales_summary, "sensitive": False, "args": ["region"],
                          "description": "Get Q3 revenue for a region (north/south/east/west)"},
    "get_exchange_rate": {"fn": get_exchange_rate, "sensitive": False,
                          "args": ["from_currency", "to_currency"],
                          "description": "Get the latest dated reference exchange rate between two ISO 4217 currency codes using the Frankfurter API"},
    "send_email": {"fn": send_email, "sensitive": True, "args": ["to", "subject", "body"],
                   "description": "Send an email"},
    "create_purchase_order": {"fn": _create_purchase_order, "sensitive": True,
                              "args": ["item", "quantity", "unit_price"],
                              "description": "Create a purchase order (quantity and unit_price are numbers)"},
}


def describe_tools():
    """Text list of tools for the planning prompt."""
    return "\n".join(f"- {n}({', '.join(t['args'])}): {t['description']}" for n, t in TOOLS.items())


def validate_tool_args(name, args):
    """Validate a planned call against the tool's complete argument schema."""
    if name not in TOOLS:
        raise ValueError("Unknown tool '{}'".format(name))
    if not isinstance(args, dict):
        raise ValueError("Arguments for {} must be an object.".format(name))

    expected = set(TOOLS[name]["args"])
    supplied = set(args)
    optional = {"vendor_quotes"} if name == "create_purchase_order" else set()
    if not expected.issubset(supplied) or supplied - expected - optional:
        missing = sorted(expected - supplied)
        extra = sorted(supplied - expected - optional)
        raise ValueError(
            "Invalid arguments for {} (missing: {}; extra: {}).".format(
                name, ", ".join(missing) or "none", ", ".join(extra) or "none"
            )
        )

    if name == "get_leave_balance":
        _nonempty_string(args["employee_name"], "employee_name")
    elif name == "get_sales_summary":
        _nonempty_string(args["region"], "region")
    elif name == "get_exchange_rate":
        for key in ("from_currency", "to_currency"):
            value = args[key]
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value):
                raise ValueError("{} must be a three-letter currency code.".format(key))
    elif name == "send_email":
        for key in ("to", "subject", "body"):
            _nonempty_string(args[key], key)
    elif name == "create_purchase_order":
        _nonempty_string(args["item"], "item")
        quantity = args["quantity"]
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer.")
        price = args["unit_price"]
        if (isinstance(price, bool) or not isinstance(price, (int, float))
                or not math.isfinite(price) or price <= 0):
            raise ValueError("unit_price must be a positive finite number.")
        quotes = args.get("vendor_quotes", [])
        if not isinstance(quotes, list) or any(not isinstance(q, str) or not q.strip() for q in quotes):
            raise ValueError("vendor_quotes must be a list of non-empty strings.")

    return args


def _nonempty_string(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a non-empty string.".format(name))


def run_tool(name, args):
    """Run a tool safely. Errors are returned as data so one bad tool never crashes the workflow."""
    if name not in TOOLS:
        return {"error": f"Unknown tool '{name}'"}
    if name == "create_purchase_order":
        return {
            "error": "Direct purchase order execution is blocked. Business approval is required."
        }
    try:
        validate_tool_args(name, args)
        return TOOLS[name]["fn"](**args)
    except Exception as e:
        return {"error": str(e)}


def execute_approved_purchase_order(args, requirement, approver_role):
    """Only execute a purchase after business approval validation."""

    if not isinstance(requirement, dict):
        return {"error": "Missing business policy requirement."}

    try:
        validate_tool_args("create_purchase_order", args)
        policy.validate_business_approval(
            requirement,
            approver_role
        )

        return _create_purchase_order(
            item=args["item"],
            quantity=args["quantity"],
            unit_price=args["unit_price"]
        )

    except Exception as e:
        return {"error": str(e)}
