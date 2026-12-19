
"""FastAPI app: HTTP layer for the agent, RAG, database and policies."""

import os

from dotenv import load_dotenv
load_dotenv()

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional

import agent
import auth
import db
import rag
import policy_extractor
from policy_store import policy_to_dict


app = FastAPI(title="Agentic Workflow MVP")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173"
        ).split(",") if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*"]
)


class NewRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    policy_id: Optional[int] = None


class ExtractPolicyRequest(BaseModel):
    filename: str


class PolicyReviewRequest(BaseModel):
    approved: bool
    review_notes: str = ""

class BusinessApproval(BaseModel):
    approved: bool = True
    reason: str = Field(default="", max_length=2000)


class ActionApproval(BaseModel):
    reason: str = Field(default="", max_length=2000)


@app.post("/requests/{rid}/business-approve")
def business_approve(
    rid: int, body: BusinessApproval,
    approver=Depends(auth.require_approver)
):
    try:
        agent.approve_business(
            rid,
            approver["role"],
            body.approved,
            body.reason,
            approver_username=approver["username"]
        )
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))

    return db.get_request(rid)


@app.get("/auth/me")
def approver_identity(approver=Depends(auth.require_approver)):
    return approver


@app.get("/health")
def health():
    try:
        with db.conn() as connection:
            connection.execute("SELECT 1")
    except Exception:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok", "database": "ok"}


@app.post("/documents")
def upload_document(
    file: UploadFile = File(...), approver=Depends(auth.require_approver)
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")

    filename = os.path.basename(file.filename)
    upload_dir = os.getenv("UPLOAD_DIR", "data/uploads")
    os.makedirs(upload_dir, exist_ok=True)
    path = os.path.join(upload_dir, filename)

    try:
        with open(path, "wb") as output:
            output.write(file.file.read())

        chunks = rag.ingest_pdf(path, filename)
    except Exception as e:
        raise HTTPException(400, "Could not process PDF: {}".format(e))

    if chunks == 0:
        raise HTTPException(
            400, "No text found in PDF (scanned PDFs are not supported)"
        )

    db.add_document(filename, chunks)
    return {"filename": filename, "chunks": chunks}


@app.get("/documents")
def documents(approver=Depends(auth.require_approver)):
    return db.list_documents()


# ---------------- POLICY ENDPOINTS ----------------

@app.post("/policies/extract")
def extract_policy(
    body: ExtractPolicyRequest,
    approver=Depends(auth.require_approver)
):
    filename = os.path.basename(body.filename)

    uploaded = [
        item for item in db.list_documents()
        if item["filename"] == filename
    ]
    if not uploaded:
        raise HTTPException(404, "Uploaded document not found")

    passages = rag.search_source(filename)
    if not passages:
        raise HTTPException(
            400, "No indexed passages found for this document"
        )

    try:
        policy = policy_extractor.extract_policy(passages)
        config = policy_to_dict(policy)

        policy_id = db.create_policy(
            policy_name=policy.policy_name,
            source_filename=filename,
            version=policy.version,
            config=config
        )

        return db.get_policy(policy_id)

    except Exception as e:
        raise HTTPException(
            422, "Policy extraction failed or needs review: {}".format(e)
        )


@app.get("/policies")
def policies(status: str = None, approver=Depends(auth.require_approver)):
    allowed = {None, "pending_review", "active", "rejected"}
    if status not in allowed:
        raise HTTPException(400, "Invalid policy status")
    return db.list_policies(status)


@app.get("/policies/{policy_id}")
def policy_detail(
    policy_id: int, approver=Depends(auth.require_approver)
):
    result = db.get_policy(policy_id)
    if not result:
        raise HTTPException(404, "Policy not found")
    return result


@app.post("/policies/{policy_id}/review")
def review_policy(
    policy_id: int, body: PolicyReviewRequest,
    approver=Depends(auth.require_approver)
):
    policy = db.get_policy(policy_id)
    if not policy:
        raise HTTPException(404, "Policy not found")

    changed = db.review_policy(
        policy_id,
        body.approved,
        body.review_notes,
        reviewed_by=approver["username"]
    )

    if not changed:
        raise HTTPException(
            409, "Policy has already been reviewed"
        )

    return db.get_policy(policy_id)


# ---------------- AGENT ENDPOINTS ----------------

@app.post("/requests")
def create_request(
    body: NewRequest, approver=Depends(auth.require_approver)
):
    if not body.text.strip():
        raise HTTPException(400, "Request text is empty")

    if body.policy_id is not None:
        policy = db.get_active_policy(body.policy_id)
        if not policy:
            raise HTTPException(
                400, "Selected policy does not exist or is not active."
            )

    return db.get_request(
        agent.start_request(
            body.text.strip(),
            policy_id=body.policy_id
        )
    )


@app.get("/requests")
def requests_list(approver=Depends(auth.require_approver)):
    return db.list_requests()


@app.get("/requests/{rid}")
def request_detail(
    rid: int, approver=Depends(auth.require_approver)
):
    req = db.get_request(rid)
    if not req:
        raise HTTPException(404, "Request not found")
    return req


def _decide(rid, approved, reason="", approver=None):
    try:
        agent.decide(
            rid, approved, reason=reason,
            approver_role=approver["role"],
            approver_username=approver["username"]
        )
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return db.get_request(rid)


@app.post("/requests/{rid}/approve")
def approve(
    rid: int, body: Optional[ActionApproval] = None,
    approver=Depends(auth.require_approver)
):
    return _decide(rid, True, body.reason if body else "", approver)


@app.post("/requests/{rid}/reject")
def reject(
    rid: int, body: Optional[ActionApproval] = None,
    approver=Depends(auth.require_approver)
):
    return _decide(rid, False, body.reason if body else "", approver)


@app.get("/metrics")
def metrics(approver=Depends(auth.require_approver)):
    return db.get_metrics()


frontend_dist = os.getenv("FRONTEND_DIST_DIR")
if frontend_dist and os.path.isdir(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
