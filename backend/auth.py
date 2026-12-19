"""Small environment-configured approver authentication for the MVP."""

import hmac
import json
import os

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials


_basic = HTTPBasic(auto_error=False)


def configured_approvers():
    raw = os.getenv("APPROVER_USERS", "").strip()
    if not raw:
        raise HTTPException(503, "Approver sign-in is not configured.")
    try:
        users = json.loads(raw)
    except (TypeError, ValueError):
        raise HTTPException(503, "APPROVER_USERS must contain a JSON object.")
    if not isinstance(users, dict) or not users:
        raise HTTPException(503, "APPROVER_USERS must contain at least one account.")
    for username, account in users.items():
        if (
            not isinstance(username, str) or not username.strip()
            or not isinstance(account, dict)
            or not isinstance(account.get("password"), str)
            or len(account["password"]) < 12
            or not isinstance(account.get("role"), str)
            or not account["role"].strip()
        ):
            raise HTTPException(
                503,
                "Each approver needs a username, a password of at least 12 characters, and a role."
            )
    return users


def require_approver(
    credentials: HTTPBasicCredentials = Depends(_basic)
):
    users = configured_approvers()
    account = users.get(credentials.username) if credentials else None
    password = account.get("password") if isinstance(account, dict) else None
    role = account.get("role") if isinstance(account, dict) else None

    password_matches = (
        isinstance(password, str)
        and credentials is not None
        and hmac.compare_digest(password, credentials.password)
    )
    if not account or not password_matches:
        raise HTTPException(
            401,
            "Invalid approver credentials.",
            headers={"WWW-Authenticate": "Basic"}
        )
    if not isinstance(role, str) or not role.strip():
        raise HTTPException(503, "Approver account is missing a role.")

    return {"username": credentials.username, "role": role.strip().casefold()}
