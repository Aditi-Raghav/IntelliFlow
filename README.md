# IntelliFlow

### Intelligent Workflows. Autonomous Execution.

An agentic AI platform for enterprise workflow automation.

Request → LLM plan → RAG over PDFs + business tools → **human approval for sensitive actions** → cited answer
with hallucination check. One agent, no frameworks.

## Run it (two terminals)

**Backend** (Python 3.10+)
```bash
cd backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # then set GROQ_API_KEY in .env
uvicorn main:app --reload                             # http://localhost:8000/docs
```
**Frontend** (Node 18+)
```bash
cd frontend
npm install
npm run dev                                           # http://localhost:5173
```
**Tests:** `cd backend && pytest` (uses a fake LLM, no API key or credits needed)

**RAG tuning** (optional environment variables):

- `RAG_CHUNK_SIZE` — maximum chunk length in characters (default `800`).
- `RAG_CHUNK_OVERLAP` — overlap between chunks in characters (default `100`).
- `RAG_MIN_RELEVANCE` — minimum normalized retrieval relevance from `0` to `1` (default `0.30`; higher is stricter).
- `RAG_EMBEDDING_MODEL` — Sentence Transformers model name (default `all-MiniLM-L6-v2`).

**Approver accounts:** set `APPROVER_USERS` in `backend/.env` to a JSON object that maps each username to a password and assigned role. For example:

```dotenv
APPROVER_USERS={"reviewer":{"password":"use-a-unique-long-password","role":"reviewer"},"team_lead":{"password":"use-a-different-long-password","role":"team lead"},"department_head":{"password":"use-another-long-password","role":"department head"},"finance_director":{"password":"use-a-fourth-long-password","role":"finance director"}}
```

Workspace data and request, document, policy, and approval endpoints require a configured account. The health check remains public for the hosting platform. Restart the backend after changing this setting. For a real deployment, serve the app over HTTPS; this MVP uses HTTP Basic credentials and does not connect to an organizational identity provider.

## Try it
1. Upload `sample_docs/company_policy.pdf` (regenerate with `python scripts/make_sample_pdf.py`).
2. Ask: *"What approvals do we need to buy 2 laptops at $1,000 each? Create the purchase order."*
   → the agent searches the PDF, then **pauses** for your approval before `create_purchase_order` runs.
3. Check the execution log, citations, and the metrics bar.

You can also ask: *"What is the latest USD to EUR exchange rate?"* The agent can call [Frankfurter's public API](https://frankfurter.dev/) and report its dated reference rate. The API needs no key. These rates are for reference and accounting workflows, not live trading quotes.

## Files (backend/)
| File | Job |
|---|---|
| `main.py` | FastAPI routes |
| `agent.py` | plan → retrieve/tools → approval → answer |
| `llm.py` | Groq chat-completions call (JSON mode, 1 retry) |
| `rag.py` | PyPDF → chunks → ChromaDB + Sentence Transformers |
| `tools.py` | Business tools; includes a live Frankfurter exchange-rate lookup, while `sensitive=True` actions need approval |
| `evaluation.py` | Hallucination checks (citations valid, numbers supported, word-overlap score) |
| `db.py` | SQLite: requests, approval status, logs, documents, metrics |

## Failure handling
Invalid LLM plans fail closed. Transient LLM/network errors are retried once, then the
request is marked `failed` with the error. Tool failures are logged and fail the request; retrieval failures are logged and the agent reports when evidence is missing.

## Known limits (MVP)
No organizational identity-provider integration, most business tools use fake data (the exchange-rate lookup is read-only and external), scanned PDFs not supported, hallucination check is heuristic, first run downloads the
embedding model (~90 MB), request runs synchronously (UI waits ~5-15 s).
## Deploy as one service

The root `Dockerfile` builds the frontend and backend together. `render.yaml` configures a free Render web service. The Vite development proxy uses `/api`; the production frontend calls the API on the same host.

For a free demo, create a Render Blueprint from this GitHub repository and provide `GROQ_API_KEY` and `APPROVER_USERS` as private environment values in Render. Do not commit either value. The first start downloads the embedding model (~90 MB), so startup can take several minutes and available memory may limit the service. Free services sleep when idle, and local files can be cleared on restart or spin-down. Treat uploaded documents, the SQLite database, and the Chroma index as temporary demo data. See [Render free service limitations](https://render.com/docs/free).

Render checks `/health`; the app is served over the same HTTPS origin. The health endpoint is public; workspace and approval APIs require configured sign-in.
