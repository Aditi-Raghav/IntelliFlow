# IntelliFlow

### Intelligent Workflows. Autonomous Execution.

**An agentic AI platform for enterprise workflow automation**

IntelliFlow turns a business request into a clear, multi-step workflow. It can search company documents, check business rules, use connected tools, and prepare a response with citations. Sensitive actions pause for a human approver before they run.

> **Live demo:** [intelliflow-pcmi.onrender.com](https://intelliflow-pcmi.onrender.com) · **Source:** [Aditi-Raghav/IntelliFlow](https://github.com/Aditi-Raghav/IntelliFlow)

## How it works

```mermaid
flowchart LR
    A[Business request] --> B[Plan steps]
    B --> C[Search company knowledge]
    B --> D[Validate and call tools]
    C --> E[Check evidence and policy]
    D --> E
    E -->|Sensitive action| F[Wait for approver]
    F --> G[Execute approved action]
    E -->|Read-only workflow| H[Structured answer with citations]
    G --> H
```

## What you can do

- **Ask in plain language:** Submit a question or action request from the workspace.
- **Search enterprise knowledge:** Upload text-based PDFs and retrieve relevant passages with page references.
- **Apply purchase policy:** Extract policy rules from a PDF, review them, then use active policies when checking a purchase.
- **Use business tools:** Look up leave balances and regional sales, retrieve a dated exchange rate from Frankfurter, or prepare a purchase order.
- **Require human approval:** Sensitive actions such as purchase orders and emails are held until the required approver approves them. The approver’s configured role is checked by the backend.
- **Inspect the workflow:** Review plans, tool results, approval history, citations, audit events, and quality metrics in the interface.
- **Check answer grounding:** Responses are checked for citation and number support, with a warning when the evidence may not support a claim.
- **Handle failures clearly:** Invalid plans fail closed; retrieval and tool failures are recorded and surfaced in the request status.

## Technology

| Area | Tools |
| --- | --- |
| Frontend | React 18, Vite, Tailwind CSS |
| API | Python 3.11, FastAPI, Pydantic |
| Agent and model | Groq API with structured planning output |
| Document search | PyPDF, Sentence Transformers, ChromaDB |
| Policies and audit data | SQLite |
| External data | Frankfurter reference exchange-rate API |
| Deployment | Docker, Render Blueprint |

## Try the demo

1. Open the [live app](https://intelliflow-pcmi.onrender.com) and sign in with an approver account configured for the demo.
2. In **Knowledge base**, upload `sample_docs/company_policy.pdf`.
3. In **Policies**, extract the policy from the uploaded document and review it. Only an active policy can be used for a purchase.
4. Create this request:

   > What approvals do we need to buy 2 laptops at $1,000 each? Create the purchase order.

5. Follow the approval steps shown in the app. The purchase order should execute only after the required policy and business approvals are satisfied.
6. Open the request details to inspect the plan, citations, approval history, tool result, and grounding check.

For a quick read-only tool example, ask for the latest USD to EUR reference exchange rate. The result includes its observation date and comes from Frankfurter.

### Workspace Overview
<img width="2844" height="1625" alt="image" src="https://github.com/user-attachments/assets/e069e3b9-28fa-4de2-8661-e0a354d849d1" />

### Request Workflow
<img width="2868" height="1618" alt="image" src="https://github.com/user-attachments/assets/23c9dcd8-6f69-4657-94f3-3f49dddabbb2" />

### Policy Management
<img width="2865" height="1604" alt="image" src="https://github.com/user-attachments/assets/ed6d6c3c-7a54-4f98-9dab-f90065f94b70" />



## Run locally

### Requirements

- Python 3.10 or newer
- Node.js 20 or newer
- A Groq API key for running real requests

### 1. Configure the backend

From the repository root:

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env
```

Edit `backend/.env` and set `GROQ_API_KEY`. Configure `APPROVER_USERS` as a JSON object whose accounts each have a username, a password of at least 12 characters, and a role. Use unique demo passwords and keep this file private.

Example shape (replace every example password):

```dotenv
APPROVER_USERS={"reviewer":{"password":"replace-with-a-unique-password","role":"reviewer"},"team_lead":{"password":"replace-with-another-password","role":"team lead"},"department_head":{"password":"replace-with-a-third-password","role":"department head"},"finance_director":{"password":"replace-with-a-fourth-password","role":"finance director"}}
```

Start the API:

```bash
uvicorn main:app --reload
```

The API runs at `http://localhost:8000`; its interactive API reference is at `http://localhost:8000/docs`.

### 2. Start the frontend

In a second terminal, from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Sign in with one of the accounts in `APPROVER_USERS` to access requests, documents, policies, and metrics.

### Run backend tests

```bash
cd backend
pytest -q
```

The test suite uses a fake model client and does not need a Groq key.

## Deploy on Render

The root `Dockerfile` builds and serves the frontend and API together. `render.yaml` defines a free Render web service and its `/health` check.

1. Create a Blueprint from the public GitHub repository, using the `main` branch and the root `render.yaml` file.
2. Set `GROQ_API_KEY` and `APPROVER_USERS` as private environment values in Render. Never commit either value.
3. Deploy and open the service URL shown in the Render dashboard.

The free demo can sleep when idle. Its local database, uploaded documents, and search index are temporary and may be cleared after a restart or spin-down. The first start may take several minutes while the embedding model is downloaded. See [Render’s free service limitations](https://render.com/docs/free).

## Project structure

```text
.
├── backend/
│   ├── agent.py             # Planning, retrieval, approvals, and responses
│   ├── auth.py              # Role-based approver identity for the demo
│   ├── db.py                # SQLite request, policy, and audit records
│   ├── evaluation.py        # Citation and grounding checks
│   ├── main.py              # FastAPI endpoints and static app serving
│   ├── policy*.py           # Policy extraction, storage, and validation
│   ├── rag.py               # PDF parsing, embeddings, and retrieval
│   ├── tools.py             # Tool schemas, validation, and integrations
│   └── tests/               # Backend test suite
├── frontend/                # React and Vite application
├── sample_docs/             # Sample purchase policy PDF
├── scripts/                 # Sample document utilities
├── Dockerfile               # Combined frontend and backend image
└── render.yaml              # Render Blueprint configuration
```

## Demo scope and limitations

- Approver accounts are configured through environment variables. This is a small demo identity layer, not company single sign-on or an organizational identity provider.
- Purchase orders are generated as demo records, and email sending is simulated. No real order or email is sent.
- Leave balances and sales summaries use sample data; exchange rates are fetched from an external public API.
- Scanned or image-only PDFs are not supported; PDFs need selectable text.
- The grounding check is a heuristic and should be reviewed by a person.
- Render’s free instance is intended for demonstration. Do not use this setup for real company data or production transactions.
