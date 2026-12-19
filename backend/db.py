
"""SQLite helpers for requests, documents, logs and company policies."""

import json
import os
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT NOT NULL,
  status TEXT NOT NULL,
  policy_id INTEGER,
  policy_snapshot TEXT,
  business_approval TEXT,
  plan TEXT, context TEXT, tool_results TEXT, pending_steps TEXT,
  answer TEXT, metrics TEXT, error TEXT, error_category TEXT, created_at TEXT
);

CREATE TABLE IF NOT EXISTS logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id INTEGER, level TEXT, category TEXT, message TEXT, created_at TEXT
);

CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id INTEGER NOT NULL,
  stage TEXT NOT NULL,
  action_index INTEGER NOT NULL,
  action TEXT NOT NULL,
  description TEXT NOT NULL,
  arguments TEXT NOT NULL,
  decision TEXT NOT NULL,
  approver_username TEXT,
  approver_role TEXT,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT, chunks INTEGER, uploaded_at TEXT
);

CREATE TABLE IF NOT EXISTS policies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  policy_name TEXT NOT NULL,
  source_filename TEXT NOT NULL,
  version TEXT NOT NULL,
  config TEXT NOT NULL,
  status TEXT NOT NULL,
  review_notes TEXT,
  reviewed_by TEXT,
  created_at TEXT NOT NULL,
  reviewed_at TEXT
);
"""

JSON_FIELDS = {
    "plan", "context", "tool_results", "pending_steps",
    "answer", "metrics", "policy_snapshot", "business_approval"
}
UPDATABLE = JSON_FIELDS | {"status", "error", "error_category", "policy_id"}


def conn():
    path = os.getenv("DB_PATH", "data/app.db")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript(SCHEMA)
    columns = {
        row["name"]
        for row in c.execute("PRAGMA table_info(requests)").fetchall()
    }

    for column in ("policy_id", "policy_snapshot", "business_approval"):
        if column not in columns:
            sql_type = "INTEGER" if column == "policy_id" else "TEXT"
            c.execute(
                "ALTER TABLE requests ADD COLUMN {} {}".format(
                    column, sql_type
                )
            )
    log_columns = {
        row["name"] for row in c.execute("PRAGMA table_info(logs)").fetchall()
    }
    if "category" not in log_columns:
        c.execute("ALTER TABLE logs ADD COLUMN category TEXT")
    if "error_category" not in columns:
        c.execute("ALTER TABLE requests ADD COLUMN error_category TEXT")
    approval_columns = {
        row["name"] for row in c.execute("PRAGMA table_info(approvals)").fetchall()
    }
    if "approver_username" not in approval_columns:
        c.execute("ALTER TABLE approvals ADD COLUMN approver_username TEXT")
    policy_columns = {
        row["name"] for row in c.execute("PRAGMA table_info(policies)").fetchall()
    }
    if "reviewed_by" not in policy_columns:
        c.execute("ALTER TABLE policies ADD COLUMN reviewed_by TEXT")
    return c


def now():
    return datetime.utcnow().isoformat(timespec="seconds")


def _row(row):
    if row is None:
        return None
    data = dict(row)
    for field in JSON_FIELDS:
        if data.get(field):
            data[field] = json.loads(data[field])
    return data


def create_request(text):
    with conn() as c:
        cur = c.execute(
            "INSERT INTO requests (text, status, created_at) VALUES (?, ?, ?)",
            (text, "planning", now())
        )
        return cur.lastrowid


def update_request(rid, **fields):
    if not fields:
        return

    sets, values = [], []
    for key, value in fields.items():
        if key not in UPDATABLE:
            raise ValueError("Cannot update field {}".format(key))
        sets.append("{} = ?".format(key))
        values.append(
            json.dumps(value) if key in JSON_FIELDS else value
        )

    with conn() as c:
        c.execute(
            "UPDATE requests SET {} WHERE id = ?".format(", ".join(sets)),
            (*values, rid)
        )


def transition_request(
    rid, expected_status, new_status, approval_records=None, **fields
):
    """Atomically claim a one-way workflow transition."""
    updates = {"status": new_status, **fields}
    sets, values = [], []
    for key, value in updates.items():
        if key not in UPDATABLE:
            raise ValueError("Cannot update field {}".format(key))
        sets.append("{} = ?".format(key))
        values.append(json.dumps(value) if key in JSON_FIELDS else value)
    with conn() as c:
        cur = c.execute(
            "UPDATE requests SET {} WHERE id = ? AND status = ?".format(", ".join(sets)),
            (*values, rid, expected_status)
        )
        if cur.rowcount == 1:
            for record in approval_records or []:
                c.execute(
                    """INSERT INTO approvals
                    (request_id, stage, action_index, action, description,
                     arguments, decision, approver_username, approver_role,
                     reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        rid,
                        record["stage"],
                        record["action_index"],
                        record["action"],
                        record["description"],
                        json.dumps(record["arguments"]),
                        record["decision"],
                        record.get("approver_username"),
                        record.get("approver_role"),
                        record.get("reason", ""),
                        now()
                    )
                )
        return cur.rowcount == 1


def _approval_rows(c, rid):
    rows = c.execute(
        "SELECT * FROM approvals WHERE request_id = ? ORDER BY id", (rid,)
    ).fetchall()
    records = []
    for row in rows:
        item = dict(row)
        item["arguments"] = json.loads(item["arguments"])
        records.append(item)
    return records


def get_request(rid):
    with conn() as c:
        req = _row(
            c.execute(
                "SELECT * FROM requests WHERE id = ?", (rid,)
            ).fetchone()
        )
        if req:
            logs = c.execute(
                "SELECT level, category, message, created_at FROM logs "
                "WHERE request_id = ? ORDER BY id",
                (rid,)
            )
            req["logs"] = [dict(item) for item in logs]
            req["approval_records"] = _approval_rows(c, rid)
        return req


def list_requests():
    with conn() as c:
        requests = [
            _row(row) for row in c.execute(
                "SELECT * FROM requests ORDER BY id DESC"
            ).fetchall()
        ]
        for request in requests:
            request["approval_records"] = _approval_rows(c, request["id"])
        return requests


def add_log(rid, message, level="info", category=None):
    with conn() as c:
        c.execute(
            "INSERT INTO logs "
            "(request_id, level, category, message, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (rid, level, category, message, now())
        )


def add_document(filename, chunks):
    with conn() as c:
        c.execute(
            "INSERT INTO documents (filename, chunks, uploaded_at) "
            "VALUES (?, ?, ?)",
            (filename, chunks, now())
        )


def list_documents():
    with conn() as c:
        return [
            dict(row)
            for row in c.execute(
                "SELECT * FROM documents ORDER BY id DESC"
            )
        ]


# ---------------- POLICY STORAGE ----------------

def create_policy(policy_name, source_filename, version, config):
    with conn() as c:
        cur = c.execute(
            """
            INSERT INTO policies
            (policy_name, source_filename, version, config, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                policy_name,
                source_filename,
                version,
                json.dumps(config),
                "pending_review",
                now()
            )
        )
        return cur.lastrowid


def get_policy(policy_id):
    with conn() as c:
        row = c.execute(
            "SELECT * FROM policies WHERE id = ?", (policy_id,)
        ).fetchone()

    if not row:
        return None

    result = dict(row)
    result["config"] = json.loads(result["config"])
    return result


def list_policies(status=None):
    with conn() as c:
        if status:
            rows = c.execute(
                "SELECT * FROM policies WHERE status = ? ORDER BY id DESC",
                (status,)
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM policies ORDER BY id DESC"
            ).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        item["config"] = json.loads(item["config"])
        results.append(item)
    return results


def review_policy(policy_id, approved, review_notes=None, reviewed_by=None):
    status = "active" if approved else "rejected"

    with conn() as c:
        cur = c.execute(
            """
            UPDATE policies
            SET status = ?, review_notes = ?, reviewed_by = ?, reviewed_at = ?
            WHERE id = ? AND status = 'pending_review'
            """,
            (status, review_notes, reviewed_by, now(), policy_id)
        )
        return cur.rowcount == 1


def get_active_policy(policy_id):
    policy = get_policy(policy_id)
    if not policy or policy["status"] != "active":
        return None
    return policy


def get_metrics():
    rows = list_requests()
    done = [
        row for row in rows
        if row["status"] == "completed" and row.get("metrics")
    ]

    def avg(key):
        vals = [
            row["metrics"][key]
            for row in done
            if key in row["metrics"]
            and isinstance(row["metrics"][key], (int, float))
            and not isinstance(row["metrics"][key], bool)
        ]
        return round(sum(vals) / len(vals), 2) if vals else None

    count = lambda status: sum(
        1 for row in rows if row["status"] == status
    )
    approvals = [
        item for row in rows
        for item in row.get("approval_records", [])
    ]
    decided_approvals = [
        item for item in approvals
        if item.get("decision") in {"approved", "rejected"}
    ]
    tool_calls = [
        item for row in rows for item in (row.get("tool_results") or [])
        if isinstance(item, dict)
    ]
    successful_tools = sum(
        1 for item in tool_calls
        if not (isinstance(item.get("result"), dict)
                and "error" in item["result"])
    )
    failed = count("failed")

    def ratio(numerator, denominator):
        return round(numerator / denominator, 2) if denominator else None

    return {
        "total_requests": len(rows),
        "completed": len(done),
        "failed": failed,
        "rejected": count("rejected"),
        "pending_approval": count("pending_approval"),
        "pending_business_approval": count("pending_business_approval"),
        "success_rate": round(len(done) / len(rows), 2) if rows else None,
        "failure_rate": ratio(failed, len(rows)),
        "approval_rate": ratio(
            sum(1 for item in decided_approvals if item["decision"] == "approved"),
            len(decided_approvals)
        ),
        "tool_success_rate": ratio(successful_tools, len(tool_calls)),
        "avg_latency_ms": avg("latency_ms"),
        "avg_grounding_score": avg("grounding_score"),
        "avg_retrieval_relevance": avg("retrieval_relevance"),
        "flagged_answers": sum(
            1 for row in done if row["metrics"].get("flagged")
        )
    }
