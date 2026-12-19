import { useEffect, useMemo, useRef, useState } from "react";

const APPROVER_SESSION_KEY = "agentic-workflow-approver";
function readApproverCredentials() {
  if (typeof window === "undefined") return null;
  try { return JSON.parse(window.sessionStorage.getItem(APPROVER_SESSION_KEY) || "null"); }
  catch { return null; }
}

let apiApproverCredentials = readApproverCredentials();
const API_PREFIX = import.meta.env.DEV ? "/api" : "";

function basicAuthorization(credentials) {
  return `Basic ${window.btoa(`${credentials.username}:${credentials.password}`)}`;
}

function saveApproverCredentials(credentials) {
  apiApproverCredentials = credentials;
  window.sessionStorage.setItem(APPROVER_SESSION_KEY, JSON.stringify(credentials));
}

function clearApproverCredentials() {
  apiApproverCredentials = null;
  if (typeof window !== "undefined") window.sessionStorage.removeItem(APPROVER_SESSION_KEY);
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Authorization") && apiApproverCredentials) {
    headers.set("Authorization", basicAuthorization(apiApproverCredentials));
  }
  const response = await fetch(`${API_PREFIX}${path}`, { ...options, headers });
  const raw = await response.text();
  let data = {};
  try { data = raw ? JSON.parse(raw) : {}; } catch { data = { detail: raw }; }
  if (!response.ok) {
    const detail = data.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg).filter(Boolean).join(" · ")
      : detail;
    throw new Error(message || "The request could not be completed.");
  }
  return data;
}

function post(path, body = {}) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: "grid" },
  { id: "requests", label: "Requests", icon: "inbox" },
  { id: "knowledge", label: "Knowledge base", icon: "file" },
  { id: "policies", label: "Policies", icon: "shield" },
];

const EXAMPLES = [
  { label: "Check a policy", prompt: "How many vacation days does Alice have left, and what is our carry-forward policy?" },
  { label: "Prepare a purchase", prompt: "What approvals do we need to buy 2 laptops at $1,000 each? Create the purchase order." },
  { label: "Check an exchange rate", prompt: "What is the latest USD to EUR exchange rate?" },
];

const PAGE_COPY = {
  overview: ["Overview", "Monitor requests, approval queues, quality metrics, and recent activity."],
  requests: ["Requests", "Inspect plans, approvals, evidence, tool results, and audit history."],
  knowledge: ["Knowledge base", "Upload PDFs for grounded answers and purchase rule extraction."],
  policies: ["Policies", "Review and activate purchase rules before they can be applied."],
};

function Icon({ name, size = 18 }) {
  const common = { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
  const shapes = {
    grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></>,
    inbox: <><path d="M4 5.5h16l1 10.5v3H3v-3L4 5.5Z"/><path d="M3.5 14h5l1.5 2h4l1.5-2h5"/><path d="M8 9h8"/></>,
    file: <><path d="M7 3.5h7l4 4v13H7a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z"/><path d="M14 3.5v5h5M8.5 13h7M8.5 16.5h7"/></>,
    shield: <><path d="M12 3 20 6v5.5c0 4.5-3.1 7.7-8 9.5-4.9-1.8-8-5-8-9.5V6l8-3Z"/><path d="m8.5 12 2.2 2.2 4.8-5"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    search: <><circle cx="10.8" cy="10.8" r="6.5"/><path d="m16 16 4.5 4.5"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    upload: <><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5"/><path d="M4 15v4a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-4"/></>,
    check: <path d="m5 12.5 4.2 4L19.5 6.8"/>,
    clock: <><circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/></>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 9a7 7 0 0 1 11.7-2L20 9M4 15l2.8 2a7 7 0 0 0 11.7-2"/></>,
    close: <><path d="m6 6 12 12M18 6 6 18"/></>,
    alert: <><path d="M12 3 2.8 20h18.4L12 3Z"/><path d="M12 9v4.5M12 17h.01"/></>,
    dots: <><circle cx="5" cy="12" r=".8"/><circle cx="12" cy="12" r=".8"/><circle cx="19" cy="12" r=".8"/></>,
  };
  return <svg {...common}>{shapes[name] || shapes.grid}</svg>;
}

function formatPercent(value) {
  return typeof value === "number" ? `${Math.round(value * 100)}%` : "—";
}

function formatLatency(value) {
  if (typeof value !== "number") return "—";
  return value >= 1000 ? `${(value / 1000).toFixed(1)}s` : `${Math.round(value)}ms`;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value.endsWith("Z") ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function statusLabel(status) {
  return ({
    pending_approval: "Action approval",
    pending_business_approval: "Business approval",
    completed: "Completed",
    rejected: "Rejected",
    failed: "Failed",
    planning: "Planning",
    executing_approval: "Executing",
    executing_business_approval: "Executing",
  })[status] || status?.replaceAll("_", " ") || "Unknown";
}

function StatusBadge({ status }) {
  return <span className={`status-badge status-${status || "unknown"}`}><span className="status-dot" />{statusLabel(status)}</span>;
}

function IconButton({ label, icon, onClick, disabled = false }) {
  return <button className="icon-button" type="button" aria-label={label} title={label} onClick={onClick} disabled={disabled}><Icon name={icon} size={17} /></button>;
}

function Sidebar({ page, setPage, requests, health }) {
  const pending = requests.filter((request) => ["pending_approval", "pending_business_approval"].includes(request.status)).length;
  return (
    <aside className="sidebar">
      <div className="brand-lockup">
        <div className="brand-mark"><Icon name="shield" size={21} /></div>
        <div><strong>IntelliFlow</strong><span>OPERATIONS CONSOLE</span></div>
      </div>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => (
          <button key={item.id} type="button" title={item.label} className={`nav-item ${page === item.id ? "active" : ""}`} aria-current={page === item.id ? "page" : undefined} onClick={() => setPage(item.id)}>
            <Icon name={item.icon} size={18} /><span>{item.label}</span>
            {item.id === "requests" && pending > 0 && <span className="nav-count">{pending}</span>}
          </button>
        ))}
      </nav>
      <div className="sidebar-spacer" />
      <div className="workspace-card">
        <div className="workspace-avatar">AC</div>
        <div className="workspace-meta"><strong>Company workspace</strong><span>Workflows and Approvals</span></div>
        <Icon name="dots" size={18} />
      </div>
      <div className="sidebar-footer"><span className={`connection-indicator ${health ? "online" : "offline"}`} />API {health ? "connected" : "unavailable"}</div>
    </aside>
  );
}

function MobileNav({ page, setPage, requests }) {
  const pending = requests.filter((request) => ["pending_approval", "pending_business_approval"].includes(request.status)).length;
  return <nav className="mobile-nav" aria-label="Main navigation">
    {NAV_ITEMS.map((item) => (
      <button key={item.id} type="button" className={`mobile-nav-item ${page === item.id ? "active" : ""}`} aria-current={page === item.id ? "page" : undefined} onClick={() => setPage(item.id)}>
        <Icon name={item.icon} size={17} /><span>{item.label}</span>
        {item.id === "requests" && pending > 0 && <span className="nav-count">{pending}</span>}
      </button>
    ))}
  </nav>;
}

function MetricCard({ label, value, hint, icon, tone = "blue" }) {
  return (
    <article className="metric-card">
      <div className={`metric-icon tone-${tone}`}><Icon name={icon} size={19} /></div>
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-hint">{hint}</div>
    </article>
  );
}

function SectionTitle({ title, description, action }) {
  return <div className="section-title-row"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>;
}

function WorkflowComposer({ onSubmit, busy, onPickExample }) {
  const [text, setText] = useState("");
  async function submit(event) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    const accepted = await onSubmit(text.trim());
    if (accepted) setText("");
  }
  return (
    <form className="composer-card" onSubmit={submit}>
      <div className="composer-heading"><div><span className="eyebrow">NEW REQUEST</span><h2>What do you need done?</h2><p>Ask a question or request an action. Sensitive actions wait for approval.</p></div><div className="composer-assurance" title="Sensitive actions require human approval"><Icon name="shield" size={17} /><span className="assurance-copy">Human review<br />before action</span></div></div>
      <textarea value={text} onChange={(event) => setText(event.target.value)} maxLength={10000} rows={3} placeholder="e.g. Check the purchase policy and prepare an order for two laptops…" aria-label="Business request" />
      <div className="composer-bottom"><div className="example-pills">{EXAMPLES.map((example) => <button key={example.label} type="button" onClick={() => { setText(example.prompt); onPickExample?.(); }}>{example.label}</button>)}</div><button className="button button-primary" type="submit" disabled={!text.trim() || busy}>{busy ? <><span className="spinner" />Working…</> : <>Run request <Icon name="arrow" size={16} /></>}</button></div>
    </form>
  );
}

function RequestSummary({ request, selected, onClick }) {
  const summary = request.answer?.summary || request.error || request.text;
  return (
    <button type="button" className={`request-summary ${selected ? "selected" : ""}`} onClick={onClick}>
      <div className="request-summary-top"><span className="request-number">#{request.id}</span><StatusBadge status={request.status} /></div>
      <strong>{request.text}</strong>
      <p>{summary}</p>
      <div className="request-summary-foot"><span>{formatDate(request.created_at)}</span><Icon name="arrow" size={15} /></div>
    </button>
  );
}

function RequestDetail({ request, onRefresh, notify, approver, onSignIn }) {
  const [reason, setReason] = useState("");
  const [logs, setLogs] = useState(null);
  const [working, setWorking] = useState(false);

  useEffect(() => { setReason(""); setLogs(null); }, [request?.id]);
  if (!request) return <div className="empty-state detail-empty"><div className="empty-icon"><Icon name="inbox" size={22} /></div><strong>Select a request</strong><p>Choose a request from the list to inspect its plan, approvals, and result.</p></div>;

  async function decide(action) {
    setWorking(true);
    try {
      await post(`/requests/${request.id}/${action}`, { reason });
      setReason("");
      notify(action === "approve" ? "Action approval recorded." : "Request rejected.", "success");
      await onRefresh();
    } catch (error) { notify(error.message, "error"); }
    finally { setWorking(false); }
  }

  async function decideBusiness(approved) {
    setWorking(true);
    try {
      await post(`/requests/${request.id}/business-approve`, {
        approved,
        reason,
      });
      setReason("");
      notify(approved ? "Business approval recorded." : "Business approval rejected.", approved ? "success" : "info");
      await onRefresh();
    } catch (error) { notify(error.message, "error"); }
    finally { setWorking(false); }
  }

  async function toggleLogs() {
    if (logs) { setLogs(null); return; }
    try { const detail = await api(`/requests/${request.id}`); setLogs(detail.logs || []); }
    catch (error) { notify(error.message, "error"); }
  }

  const check = request.answer?.hallucination_check;
  const requiredRole = request.business_approval?.requirement?.required_role;
  return (
    <article className="detail-panel">
      <div className="detail-header"><div><div className="eyebrow">REQUEST #{request.id}</div><h2>{request.text}</h2></div><StatusBadge status={request.status} /></div>
      <div className="detail-meta"><span><Icon name="clock" size={14} /> {formatDate(request.created_at)}</span>{request.policy_id && <span><Icon name="shield" size={14} /> Policy #{request.policy_id}</span>}</div>

      {request.error && <div className="notice notice-error"><Icon name="alert" size={18} /><div><strong>{request.error_category ? request.error_category.replaceAll("_", " ") : "Workflow error"}</strong><p>{request.error}</p></div></div>}

      {request.status === "pending_approval" && (
        <section className="approval-panel action-approval">
          <div className="approval-panel-heading"><div className="approval-icon"><Icon name="inbox" size={18} /></div><div><span className="eyebrow">YOUR REVIEW</span><h3>Approve the proposed action</h3></div></div>
          <p className="muted">Review the action and its arguments before allowing it to run.</p>
          <div className="approver-state">{approver ? <>Signed in as <strong>{approver.username}</strong> · {approver.role}</> : <>Sign in with an approver account to decide.</>}</div>
          <div className="action-list">{(request.pending_steps || []).map((step, index) => <div className="action-row" key={`${step.tool}-${index}`}><span className="action-index">{index + 1}</span><div><strong>{step.tool.replaceAll("_", " ")}</strong><p>{JSON.stringify(step.args)}</p></div></div>)}</div>
          <label className="field-label">Reason <span>Optional</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} rows={2} placeholder="Add context for the audit trail" /></label>
          <div className="button-row">{!approver && <button className="button button-secondary" onClick={onSignIn}>Approver sign in</button>}<button className="button button-primary" disabled={working || !approver} onClick={() => decide("approve")}>{working ? "Saving…" : "Approve action"}</button><button className="button button-danger-ghost" disabled={working || !approver} onClick={() => decide("reject")}>Reject</button></div>
        </section>
      )}

      {request.status === "pending_business_approval" && (
        <section className="approval-panel business-approval">
          <div className="approval-panel-heading"><div className="approval-icon purple"><Icon name="shield" size={18} /></div><div><span className="eyebrow">POLICY APPROVAL</span><h3>Business approval required</h3></div></div>
          <div className="required-role"><span>Required approver role</span><strong>{requiredRole || "Not specified"}</strong></div>
          <div className="approver-state">{approver ? <>Signed in as <strong>{approver.username}</strong> · {approver.role}</> : <>Sign in with an account assigned the required role.</>}</div>
          {approver && approver.role !== String(requiredRole || "").trim().toLowerCase() && <p className="role-mismatch">This account cannot approve this purchase. The required role is {requiredRole || "not configured"}.</p>}
          <label className="field-label">Reason <span>Optional</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} rows={2} placeholder="Add context for the audit trail" /></label>
          <div className="button-row">{!approver && <button className="button button-secondary" onClick={onSignIn}>Approver sign in</button>}<button className="button button-primary" disabled={working || !approver || approver.role !== String(requiredRole || "").trim().toLowerCase()} onClick={() => decideBusiness(true)}>{working ? "Saving…" : "Approve purchase"}</button><button className="button button-danger-ghost" disabled={working || !approver} onClick={() => decideBusiness(false)}>Reject</button></div>
        </section>
      )}

      {request.plan && <section className="detail-section"><SectionTitle title="Execution plan" description={request.plan.reasoning} /><ol className="plan-list">{request.plan.steps.map((step, index) => <li key={`${step.type}-${index}`}><span className={`plan-marker ${step.type === "tool" ? "tool" : "retrieve"}`}>{step.type === "tool" ? "T" : "R"}</span><div><strong>{step.type === "retrieve" ? "Document retrieval" : step.tool.replaceAll("_", " ")}</strong><p>{step.type === "retrieve" ? step.query : JSON.stringify(step.args)}</p></div></li>)}</ol></section>}

      {request.answer && <section className="detail-section answer-section"><SectionTitle title="Request result" />
        <div className="answer-summary"><div className="answer-check"><Icon name={check?.flagged ? "alert" : "check"} size={17} /></div><div><strong>{request.answer.summary}</strong><p>{request.answer.details}</p></div></div>
        {check && <div className={`evidence-banner ${check.flagged ? "warning" : "good"}`}><span className="evidence-pill">{check.status?.replaceAll("_", " ") || (check.flagged ? "Review evidence" : "Grounded")}</span><span>Grounding {formatPercent(check.grounding_score)}</span>{check.retrieval_relevance != null && <span>Retrieval {formatPercent(check.retrieval_relevance)}</span>}{check.issues?.length > 0 && <p>{check.issues.join(" · ")}</p>}</div>}
        {request.answer.citations?.length > 0 && <div className="citation-list">{request.answer.citations.map((citation) => <details className="citation-card" key={`${citation.chunk_id || citation.id}`}><summary><span className="citation-number">[{citation.id}]</span><span><strong>{citation.source}</strong><small>Page {citation.page}{citation.relevance != null ? ` · ${formatPercent(citation.relevance)} relevance` : ""}</small></span><Icon name="arrow" size={15} /></summary><blockquote>{citation.snippet}</blockquote>{citation.chunk_id && <small className="chunk-ref">Source chunk · {citation.chunk_id}</small>}</details>)}</div>}
      </section>}

      {request.tool_results?.length > 0 && <section className="detail-section"><SectionTitle title="Tool execution" description="Results returned by business tools." /><div className="tool-result-list">{request.tool_results.map((item, index) => <div className="tool-result" key={`${item.tool}-${index}`}><div><span className="tool-result-mark"><Icon name={item.result?.error ? "alert" : "check"} size={15} /></span><strong>{item.tool.replaceAll("_", " ")}</strong></div><pre>{JSON.stringify(item.result, null, 2)}</pre></div>)}</div></section>}

      {request.approval_records?.length > 0 && <section className="detail-section"><SectionTitle title="Approval history" description="Recorded decisions for this request." /><div className="approval-history">{request.approval_records.map((record) => <div className="approval-record" key={record.id}><span className={`record-decision ${record.decision}`}>{record.decision === "approved" ? <Icon name="check" size={14} /> : <Icon name="close" size={14} />}</span><div className="record-content"><div className="record-title"><strong>{record.stage === "business" ? "Business approval" : "Action approval"}</strong><span>{record.decision}</span></div><p>{record.description} · {record.action.replaceAll("_", " ")}</p><div className="record-meta">{record.approver_username && <span>{record.approver_username}</span>}{record.approver_role && <span>{record.approver_role}</span>}<span>{formatDate(record.created_at)}</span></div>{record.reason && <blockquote>“{record.reason}”</blockquote>}<details><summary>Action arguments</summary><pre>{JSON.stringify(record.arguments, null, 2)}</pre></details></div></div>)}</div></section>}

      <section className="detail-section logs-section"><button className="text-button" type="button" onClick={toggleLogs}>{logs ? "Hide execution log" : "Show execution log"}<Icon name={logs ? "close" : "arrow"} size={14} /></button>{logs && <div className="log-list">{logs.length === 0 ? <p>No execution events recorded.</p> : logs.map((item, index) => <div className="log-row" key={`${item.created_at}-${index}`}><time>{formatDate(item.created_at)}</time><span className={`log-level ${item.level}`}>{item.level}{item.category ? ` · ${item.category}` : ""}</span><p>{item.message}</p></div>)}</div>}</section>
    </article>
  );
}

function Overview({ metrics, requests, setPage, selectRequest, notify, refresh, busy, onSubmit }) {
  const pending = requests.filter((request) => ["pending_approval", "pending_business_approval"].includes(request.status));
  const recent = requests.slice(0, 5);
  return <>
    <WorkflowComposer onSubmit={onSubmit} busy={busy} />
    <div className="metric-grid">
      <MetricCard label="Total requests" value={metrics?.total_requests ?? 0} hint={`${metrics?.completed ?? 0} completed`} icon="inbox" tone="blue" />
      <MetricCard label="Success rate" value={formatPercent(metrics?.success_rate)} hint={`${metrics?.failed ?? 0} failed`} icon="check" tone="green" />
      <MetricCard label="Awaiting approval" value={(metrics?.pending_approval ?? 0) + (metrics?.pending_business_approval ?? 0)} hint={`${metrics?.rejected ?? 0} rejected`} icon="clock" tone="amber" />
      <MetricCard label="Grounding score" value={formatPercent(metrics?.avg_grounding_score)} hint={`${metrics?.flagged_answers ?? 0} flagged answers`} icon="shield" tone="purple" />
    </div>
    <div className="secondary-metrics"><div><span>Tool success</span><strong>{formatPercent(metrics?.tool_success_rate)}</strong></div><div><span>Retrieval relevance</span><strong>{formatPercent(metrics?.avg_retrieval_relevance)}</strong></div><div><span>Approval rate</span><strong>{formatPercent(metrics?.approval_rate)}</strong></div><div><span>Average latency</span><strong>{formatLatency(metrics?.avg_latency_ms)}</strong></div><div><span>Failure rate</span><strong>{formatPercent(metrics?.failure_rate)}</strong></div></div>
    <div className="overview-columns">
      <section className="surface-card">
        <SectionTitle title="Needs your attention" description="Sensitive actions stay paused until reviewed." action={pending.length > 0 && <button className="text-button" onClick={() => setPage("requests")}>View requests <Icon name="arrow" size={14} /></button>} />
        {pending.length === 0 ? <div className="empty-inline"><span className="empty-icon"><Icon name="check" size={20} /></span><div><strong>All clear</strong><p>No pending approvals right now.</p></div></div> : <div className="attention-list">{pending.slice(0, 4).map((request) => <button className="attention-row" type="button" key={request.id} onClick={() => { selectRequest(request.id); setPage("requests"); }}><span className={`attention-icon ${request.status === "pending_business_approval" ? "purple" : "amber"}`}><Icon name={request.status === "pending_business_approval" ? "shield" : "inbox"} size={17} /></span><span className="attention-copy"><strong>{request.text}</strong><small>#{request.id} · {statusLabel(request.status)}{request.business_approval?.requirement?.required_role ? ` · ${request.business_approval.requirement.required_role}` : ""}</small></span><Icon name="arrow" size={15} /></button>)}</div>}
      </section>
      <section className="surface-card">
        <SectionTitle title="Recent activity" description="Latest requests." action={<button className="text-button" onClick={() => setPage("requests")}>View all <Icon name="arrow" size={14} /></button>} />
        {recent.length === 0 ? <div className="empty-inline"><span className="empty-icon"><Icon name="clock" size={20} /></span><div><strong>No activity yet</strong><p>Your requests will appear here.</p></div></div> : <div className="activity-list">{recent.map((request) => <button type="button" className="activity-row" key={request.id} onClick={() => { selectRequest(request.id); setPage("requests"); }}><span className={`activity-mark ${request.status === "completed" ? "success" : request.status === "failed" ? "failure" : "pending"}`}><Icon name={request.status === "completed" ? "check" : request.status === "failed" ? "alert" : "clock"} size={15} /></span><span className="activity-copy"><strong>{request.text}</strong><small>#{request.id} · {formatDate(request.created_at)}</small></span><StatusBadge status={request.status} /></button>)}</div>}
      </section>
    </div>
  </>;
}

function RequestsPage({ requests, selectedId, setSelectedId, onRefresh, notify, approver, onSignIn }) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => requests.filter((request) => (filter === "all" || request.status === filter) && request.text.toLowerCase().includes(query.toLowerCase())), [requests, filter, query]);
  const selected = filtered.find((request) => request.id === selectedId) || filtered[0] || null;
  const filters = [["all", "All"], ["pending_approval", "Action approval"], ["pending_business_approval", "Business approval"], ["completed", "Completed"], ["failed", "Failed"], ["rejected", "Rejected"]];
  return <div className="request-workspace">
    <section className="request-list-panel">
      <div className="request-list-heading"><div><h2>All requests</h2><p>{requests.length} total requests</p></div><IconButton label="Refresh requests" icon="refresh" onClick={onRefresh} /></div>
      <label className="search-field"><Icon name="search" size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search requests" /></label>
      <div className="filter-chips">{filters.map(([value, label]) => <button type="button" key={value} className={filter === value ? "active" : ""} onClick={() => setFilter(value)}>{label}</button>)}</div>
      <div className="request-summaries">{filtered.length === 0 ? <div className="empty-state small"><strong>No matching requests</strong><p>Try a different filter or search.</p></div> : filtered.map((request) => <RequestSummary key={request.id} request={request} selected={selected?.id === request.id} onClick={() => setSelectedId(request.id)} />)}</div>
    </section>
    <RequestDetail request={selected} onRefresh={onRefresh} notify={notify} approver={approver} onSignIn={onSignIn} />
  </div>;
}

function KnowledgePage({ documents, onUpload, onExtract, busy }) {
  const inputRef = useRef(null);
  const uniqueDocuments = useMemo(() => {
    const seen = new Set();
    return documents.filter((document) => {
      if (seen.has(document.filename)) return false;
      seen.add(document.filename); return true;
    });
  }, [documents]);
  return <div className="knowledge-layout">
    <section className="surface-card upload-card"><div className="upload-illustration"><Icon name="upload" size={25} /></div><span className="eyebrow">DOCUMENT INGESTION</span><h2>Bring your policies and references into the workspace</h2><p>PDFs are indexed into page-level passages. The agent uses relevant passages as evidence in its answers.</p><button className="button button-primary" type="button" disabled={busy} onClick={() => inputRef.current?.click()}><Icon name="upload" size={16} />{busy ? "Uploading…" : "Upload PDF"}</button><input className="visually-hidden" ref={inputRef} type="file" accept="application/pdf,.pdf" onChange={onUpload} /></section>
    <section className="surface-card"><SectionTitle title="Indexed documents" description="Files available to retrieval and policy extraction." action={<span className="count-badge">{uniqueDocuments.length} files</span>} />
      {uniqueDocuments.length === 0 ? <div className="empty-state"><span className="empty-icon"><Icon name="file" size={21} /></span><strong>No documents uploaded</strong><p>Upload a policy PDF to enable grounded answers and purchase rule extraction.</p></div> : <div className="document-list">{uniqueDocuments.map((document) => <article className="document-row" key={document.filename}><div className="pdf-icon">PDF</div><div className="document-copy"><strong>{document.filename}</strong><span>{document.chunks} indexed passages · added {formatDate(document.uploaded_at)}</span></div><button className="button button-secondary button-small" type="button" disabled={busy} onClick={() => onExtract(document.filename)}>Extract policy</button></article>)}</div>}
    </section>
    <div className="info-strip"><span className="info-icon"><Icon name="alert" size={17} /></span><p><strong>First run note</strong> The local embedding model may download the first time a PDF is indexed. This is separate from the LLM API usage.</p></div>
  </div>;
}

function formatRuleValue(rule) {
  const money = (value) => `$${Number(value).toLocaleString()}`;
  if (rule.operator === "between_inclusive") return `${money(rule.value.min)} – ${money(rule.value.max)}`;
  const symbols = { less_than: "under", less_than_or_equal: "up to", greater_than: "over", greater_than_or_equal: "at least", equal: "exactly" };
  return `${symbols[rule.operator] || rule.operator} ${money(rule.value)}`;
}

function PolicyCard({ policy, onReview, notify, approver, onSignIn }) {
  const [notes, setNotes] = useState(policy.review_notes || "");
  const [saving, setSaving] = useState(false);
  async function review(approved) {
    setSaving(true);
    try { await onReview(policy.id, approved, notes); }
    catch (error) { notify(error.message, "error"); }
    finally { setSaving(false); }
  }
  return <article className="policy-card">
    <div className="policy-card-heading"><div className="policy-symbol"><Icon name="shield" size={19} /></div><div className="policy-heading-copy"><strong>{policy.policy_name}</strong><span>{policy.source_filename} · v{policy.version}</span></div><span className={`policy-status ${policy.status}`}>{policy.status.replaceAll("_", " ")}</span></div>
    <div className="policy-rule-list">{(policy.config?.rules || []).map((rule) => <div className="policy-rule" key={rule.rule_id}><span className="rule-dot" /><div><strong>{formatRuleValue(rule)}</strong><span>{rule.description}</span></div><div className="rule-role"><small>REQUIRED ROLE</small><b>{rule.required_role || "None"}</b>{rule.vendor_quotes_required > 0 && <small>{rule.vendor_quotes_required} vendor quotes</small>}</div></div>)}</div>
    {policy.status === "pending_review" && <div className="policy-review"><label className="field-label">Review note <span>Optional</span><input value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={2000} placeholder="Record what you checked" /></label><div className="button-row">{!approver && <button className="button button-secondary" onClick={onSignIn}>Approver sign in</button>}<button className="button button-primary" disabled={saving || !approver} onClick={() => review(true)}>{saving ? "Saving…" : "Activate policy"}</button><button className="button button-danger-ghost" disabled={saving || !approver} onClick={() => review(false)}>Reject policy</button></div><small>Activating this policy allows it to be used by future purchase requests. Sign in is required to record the reviewer.</small></div>}
    {policy.reviewed_at && <div className="policy-reviewed"><Icon name="check" size={15} />Reviewed {policy.reviewed_by ? `by ${policy.reviewed_by} ` : ""}{formatDate(policy.reviewed_at)}{policy.review_notes && <span> · {policy.review_notes}</span>}</div>}
  </article>;
}

function PoliciesPage({ policies, onReview, notify, approver, onSignIn }) {
  const pending = policies.filter((policy) => policy.status === "pending_review");
  const active = policies.filter((policy) => policy.status === "active");
  const others = policies.filter((policy) => !["pending_review", "active"].includes(policy.status));
  return <div className="policies-page">
    <div className="policy-callout"><div className="policy-callout-icon"><Icon name="shield" size={20} /></div><div><strong>Rules are checked before purchase approval</strong><p>Extracted rules stay inactive until a person reviews and activates them. The LLM proposes rules; Python applies the approved policy.</p></div></div>
    {pending.length > 0 && <section><SectionTitle title="Review required" description="Check each threshold and role against the source document before activation." /><div className="policy-stack">{pending.map((policy) => <PolicyCard key={policy.id} policy={policy} onReview={onReview} notify={notify} approver={approver} onSignIn={onSignIn} />)}</div></section>}
    <section><SectionTitle title="Active policies" description="Policies currently used by purchase workflows." />{active.length === 0 ? <div className="empty-state"><span className="empty-icon"><Icon name="shield" size={21} /></span><strong>No active policy</strong><p>Upload a procurement document in Knowledge base, extract its rules, then review and activate them here.</p></div> : <div className="policy-stack">{active.map((policy) => <PolicyCard key={policy.id} policy={policy} onReview={onReview} notify={notify} approver={approver} onSignIn={onSignIn} />)}</div>}</section>
    {others.length > 0 && <section><SectionTitle title="Archived decisions" description="Rejected policies remain available for audit history." /><div className="policy-stack">{others.map((policy) => <PolicyCard key={policy.id} policy={policy} onReview={onReview} notify={notify} approver={approver} onSignIn={onSignIn} />)}</div></section>}
  </div>;
}

function ApproverLoginDialog({ open, onClose, onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  useEffect(() => {
    if (!open) { setUsername(""); setPassword(""); setError(""); }
  }, [open]);
  if (!open) return null;

  async function submit(event) {
    event.preventDefault();
    setWorking(true); setError("");
    try { await onLogin({ username, password }); setPassword(""); }
    catch (err) { setError(err.message); }
    finally { setWorking(false); }
  }

  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="approver-dialog" role="dialog" aria-modal="true" aria-labelledby="approver-dialog-title">
      <button className="icon-button dialog-close" type="button" aria-label="Close sign in" onClick={onClose}><Icon name="close" size={16} /></button>
      <div className="dialog-mark"><Icon name="shield" size={20} /></div>
      <span className="eyebrow">WORKSPACE ACCESS</span><h2 id="approver-dialog-title">Approver sign in</h2>
      <p>Use an account configured by the workspace owner. Your role is verified by the backend.</p>
      <form onSubmit={submit}>
        <label className="field-label">Username<input autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label">Password<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        {error && <div className="login-error" role="alert">{error}</div>}
        <button className="button button-primary login-submit" type="submit" disabled={working}>{working ? "Checking account…" : "Sign in"}</button>
      </form>
      <small>Credentials are kept in this browser tab only and cleared when you sign out or close it.</small>
    </section>
  </div>;
}

function App() {
  const [page, setPage] = useState("overview");
  const [requests, setRequests] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [policies, setPolicies] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [health, setHealth] = useState(false);
  const [busy, setBusy] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [toast, setToast] = useState(null);
  const [loading, setLoading] = useState(true);
  const [approver, setApprover] = useState(null);
  const [loginOpen, setLoginOpen] = useState(false);

  function notify(message, type = "info") {
    setToast({ message, type });
    window.clearTimeout(notify.timeout);
    notify.timeout = window.setTimeout(() => setToast(null), 5000);
  }

  async function refresh() {
    if (!apiApproverCredentials) {
      try { await api("/health"); setHealth(true); }
      catch { setHealth(false); }
      setLoading(false);
      return;
    }
    const results = await Promise.allSettled([
      api("/requests"), api("/documents"), api("/policies"), api("/metrics"), api("/health"),
    ]);
    if (results[0].status === "fulfilled") setRequests(results[0].value);
    if (results[1].status === "fulfilled") setDocuments(results[1].value);
    if (results[2].status === "fulfilled") setPolicies(results[2].value);
    if (results[3].status === "fulfilled") setMetrics(results[3].value);
    setHealth(results[4].status === "fulfilled");
    const rejected = results.find((result) => result.status === "rejected");
    if (rejected) notify(`Could not refresh all data: ${rejected.reason.message}`, "error");
    setLoading(false);
  }

  useEffect(() => {
    const credentials = readApproverCredentials();
    if (!credentials) {
      setLoginOpen(true);
      refresh();
      return;
    }
    api("/auth/me").then((profile) => {
      setApprover(profile);
      return refresh();
    }).catch(() => {
      clearApproverCredentials();
      setApprover(null);
      setLoginOpen(true);
      setLoading(false);
      refresh();
    });
  }, []);

  async function signIn(credentials) {
    const profile = await api("/auth/me", {
      headers: { Authorization: basicAuthorization(credentials) },
    });
    saveApproverCredentials(credentials);
    setApprover(profile);
    setLoginOpen(false);
    notify(`Signed in as ${profile.username} · ${profile.role}.`, "success");
    await refresh();
  }

  function signOut() {
    clearApproverCredentials();
    setApprover(null);
    setRequests([]); setDocuments([]); setPolicies([]); setMetrics(null);
    setSelectedId(null); setLoginOpen(true);
    notify("Approver signed out.");
  }

  async function submitRequest(text) {
    setBusy(true);
    try {
      const request = await post("/requests", { text });
      setSelectedId(request.id);
      setPage("requests");
      notify("Workflow started.", "success");
      await refresh();
      return true;
    } catch (error) { notify(error.message, "error"); return false; }
    finally { setBusy(false); }
  }

  async function uploadDocument(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true);
    const form = new FormData(); form.append("file", file);
    try {
      const result = await api("/documents", { method: "POST", body: form });
      notify(`${result.filename} indexed into ${result.chunks} passages.`, "success");
      await refresh();
    } catch (error) { notify(error.message, "error"); }
    finally { setBusy(false); event.target.value = ""; }
  }

  async function extractPolicy(filename) {
    setBusy(true);
    try {
      const policy = await post("/policies/extract", { filename });
      setPage("policies");
      notify(`“${policy.policy_name}” extracted. Review it before activation.`, "success");
      await refresh();
    } catch (error) { notify(error.message, "error"); }
    finally { setBusy(false); }
  }

  async function reviewPolicy(id, approved, notes) {
    const policy = await post(`/policies/${id}/review`, { approved, review_notes: notes });
    notify(approved ? `“${policy.policy_name}” is active.` : `“${policy.policy_name}” was rejected.`, approved ? "success" : "info");
    await refresh();
  }

  const [title, subtitle] = PAGE_COPY[page];
  return <div className="app-shell">
    <Sidebar page={page} setPage={setPage} requests={requests} health={health} />
    <div className="app-main">
      <header className="topbar"><div className="mobile-brand"><div className="brand-mark"><Icon name="shield" size={18} /></div><strong>IntelliFlow</strong></div><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{title}</strong></div><div className="topbar-actions"><span className={`api-status ${health ? "online" : "offline"}`}><span className="status-dot" />{health ? "Backend connected" : "Backend offline"}</span><IconButton label="Refresh workspace" icon="refresh" onClick={refresh} disabled={loading} />{approver ? <div className="approver-chip"><span className="approver-avatar">{approver.username.slice(0, 1).toUpperCase()}</span><span className="approver-chip-copy"><strong>{approver.username}</strong><small>{approver.role}</small></span><button className="text-button sign-out-button" onClick={signOut}>Sign out</button></div> : <button className="button button-secondary approver-login-button" onClick={() => setLoginOpen(true)}>Approver sign in</button>}<button className="button button-primary top-new-button" onClick={() => setPage("requests")}><Icon name="plus" size={16} />New request</button></div><MobileNav page={page} setPage={setPage} requests={requests} /></header>
      <main className="page-content"><div className="page-heading"><div><div className="eyebrow">INTELLIFLOW WORKSPACE</div><h1>{title}</h1><p>{subtitle}</p></div>{page === "requests" && <span className="heading-count">{requests.length} requests</span>}</div>
        {page === "overview" && <Overview metrics={metrics} requests={requests} setPage={setPage} selectRequest={setSelectedId} notify={notify} refresh={refresh} busy={busy} onSubmit={submitRequest} />}
        {page === "requests" && <><div className="request-composer-wrap"><WorkflowComposer onSubmit={submitRequest} busy={busy} /></div><RequestsPage requests={requests} selectedId={selectedId} setSelectedId={setSelectedId} onRefresh={refresh} notify={notify} approver={approver} onSignIn={() => setLoginOpen(true)} /></>}
        {page === "knowledge" && <KnowledgePage documents={documents} onUpload={uploadDocument} onExtract={extractPolicy} busy={busy} />}
        {page === "policies" && <PoliciesPage policies={policies} onReview={reviewPolicy} notify={notify} approver={approver} onSignIn={() => setLoginOpen(true)} />}
        {loading && <div className="loading-bar"><span /></div>}
      </main>
      {toast && <div role="status" className={`toast toast-${toast.type}`}><span>{toast.type === "error" ? <Icon name="alert" size={18} /> : <Icon name="check" size={18} />}</span><p>{toast.message}</p><IconButton label="Dismiss notification" icon="close" onClick={() => setToast(null)} /></div>}
      <ApproverLoginDialog open={loginOpen} onClose={() => setLoginOpen(false)} onLogin={signIn} />
    </div>
  </div>;
}

export default App;
