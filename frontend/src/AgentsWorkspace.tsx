import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { AgentClient, type AgentApproval, type AgentCheckpoint, type AgentProject, type AgentProvider, type AgentSkill, type AgentTask } from "./app/agent-client";
import type { AuthClient } from "./app/auth-client";

function timestamp(value: string | null | undefined): string {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not recorded" : date.toLocaleString();
}
function safeJson(value: unknown): string {
  try { return JSON.stringify(value, null, 2).slice(0, 8000); } catch { return "Output could not be displayed."; }
}
function statusClass(status: string): string {
  return ["succeeded", "failed", "cancelled"].includes(status) ? "agent-status terminal" : status === "waiting_approval" ? "agent-status approval" : "agent-status";
}

function OrchestrationReport({ value }: { value: unknown }) {
  if (!value || typeof value !== "object") return null;
  const report = value as {
    enabled?: boolean;
    plan?: { steps?: Array<{ id?: string; task?: string; success_criteria?: string }>; risks?: string[] };
    verification?: { status?: string; summary?: string; findings?: string[]; revision_used?: boolean };
    reports?: Array<{ role?: string; content?: string }>;
  };
  if (!report.enabled) return null;
  const verification = report.verification;
  const status = verification?.status || "unverified";
  return <section className="agent-orchestration" aria-label="Planner Executor Verifier report">
    <div className="agent-orchestration-heading">
      <div><strong>Planner–Executor–Verifier</strong><p>Structured plan, execution and independent review</p></div>
      <span className={"agent-verification-status " + status.replaceAll("_", "-")}>{status.replaceAll("_", " ")}</span>
    </div>
    {verification?.summary && <p className="agent-verification-summary">{verification.summary}</p>}
    {report.plan?.steps?.length ? <div className="agent-plan">
      <h5>Execution plan · {report.plan.steps.length} steps</h5>
      <ol>{report.plan.steps.map((step, index) => <li key={step.id || index}>
        <strong>{step.task || "Planned task"}</strong>
        {step.success_criteria && <p>Success criteria: {step.success_criteria}</p>}
      </li>)}</ol>
    </div> : null}
    {!!report.plan?.risks?.length && <div className="agent-verification-findings"><strong>Planning risks</strong><ul>{report.plan.risks.map((risk, index) => <li key={index}>{risk}</li>)}</ul></div>}
    {!!verification?.findings?.length && <div className="agent-verification-findings"><strong>Verifier findings</strong><ul>{verification.findings.map((finding, index) => <li key={index}>{finding}</li>)}</ul></div>}
    <p className="agent-verification-footnote">{verification?.revision_used ? "One bounded revision was used." : "No revision was needed."} Model verification is advisory and does not guarantee factual correctness.</p>
    {!!report.reports?.length && <details className="agent-stage-reports">
      <summary>Inspect stage reports ({report.reports.length})</summary>
      {report.reports.map((stage, index) => <article key={index}><strong>{(stage.role || "stage").replaceAll("_", " ")}</strong><pre className="agent-output">{stage.content || "No report content."}</pre></article>)}
    </details>}
  </section>;
}

export default function AgentsWorkspace({ auth, workspaceId }: { auth: AuthClient; workspaceId: string }) {
  const api = useMemo(() => new AgentClient(auth), [auth]);
  const alive = useRef(true);
  const workspaceEpoch = useRef(0);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [providers, setProviders] = useState<AgentProvider[]>([]);
  const [skills, setSkills] = useState<AgentSkill[]>([]);
  const [projects, setProjects] = useState<AgentProject[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const selectedIdRef = useRef(selectedId);
  const refreshRequest = useRef(0);
  const detailRequest = useRef(0);
  selectedIdRef.current = selectedId;
  const [detail, setDetail] = useState<AgentTask | null>(null);
  const [checkpoints, setCheckpoints] = useState<AgentCheckpoint[]>([]);
  const [approvals, setApprovals] = useState<AgentApproval[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [providerId, setProviderId] = useState("");
  const [skillId, setSkillId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [freeOnly, setFreeOnly] = useState(false);
  const [autoRoute, setAutoRoute] = useState(false);
  const [model, setModel] = useState("");
  const [budget, setBudget] = useState("");
  const [maxSteps, setMaxSteps] = useState("25");
  const [memory, setMemory] = useState(false);
  const [orchestration, setOrchestration] = useState(false);
  const [routing, setRouting] = useState<"cost_optimized" | "balanced" | "quality_first">("cost_optimized");

  const refresh = useCallback(async (keepSelection = true, announce = true) => {
    if (!workspaceId) return;
    const requestId = ++refreshRequest.current;
    try {
      const [taskRows, providerRows, skillRows, projectRows] = await Promise.all([
        api.listTasks(workspaceId), api.providers(workspaceId), api.skills(workspaceId), api.projects(workspaceId),
      ]);
      if (!alive.current || requestId !== refreshRequest.current) return;
      setTasks(taskRows); setProviders(providerRows); setSkills(skillRows.filter((row) => row.enabled)); setProjects(projectRows);
      setProviderId((current) => current || providerRows.find((row) => row.is_enabled)?.id || "");
      const currentSelection = selectedIdRef.current;
      if (!keepSelection || !currentSelection || !taskRows.some((row) => row.id === currentSelection)) {
        const next = taskRows[0]?.id || ""; setSelectedId(next);
      }
      if (announce) setNotice("Agent workspace refreshed.");
    } catch (error) {
      if (alive.current && requestId === refreshRequest.current) setNotice(error instanceof Error ? error.message : "Could not load agent workspace.");
    }
  }, [api, workspaceId]);

  const loadDetail = useCallback(async (taskId: string) => {
    const requestId = ++detailRequest.current;
    if (!taskId || !workspaceId) { setDetail(null); setCheckpoints([]); setApprovals([]); return; }
    try {
      const [task, saved, pending] = await Promise.all([
        api.getTask(workspaceId, taskId), api.checkpoints(workspaceId, taskId), api.approvals(workspaceId, taskId),
      ]);
      if (!alive.current || requestId !== detailRequest.current) return;
      setDetail(task); setCheckpoints(saved); setApprovals(pending);
    } catch (error) {
      if (alive.current && requestId === detailRequest.current) setNotice(error instanceof Error ? error.message : "Could not load task details.");
    }
  }, [api, workspaceId]);

  useEffect(() => {
    alive.current = true;
    workspaceEpoch.current += 1;
    void refresh(false);
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void refresh(true, false);
        if (selectedIdRef.current) void loadDetail(selectedIdRef.current);
      }
    }, 5000);
    return () => {
      alive.current = false;
      workspaceEpoch.current += 1;
      refreshRequest.current += 1;
      detailRequest.current += 1;
      window.clearInterval(timer);
    };
  }, [refresh, loadDetail]);
  useEffect(() => { void loadDetail(selectedId); }, [loadDetail, selectedId]);

  async function createTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (!autoRoute && !providerId) { setNotice("Choose an enabled provider connection or enable automatic routing."); return; }
    if (freeOnly && (!providerId || providers.find((row) => row.id === providerId)?.provider !== "openrouter")) {
      setNotice("Free-only tasks require an OpenRouter connection. Automatic routing is not eligible."); return;
    }
    const steps = Number(maxSteps), limit = budget.trim() ? Number(budget) : undefined;
    if (!Number.isInteger(steps) || steps < 1 || steps > 100) { setNotice("Maximum steps must be between 1 and 100."); return; }
    if (limit !== undefined && (!Number.isFinite(limit) || limit <= 0 || limit > 1000)) { setNotice("Budget must be greater than $0 and at most $1,000."); return; }
    const operationEpoch = workspaceEpoch.current;
    const operationWorkspace = workspaceId;
    setBusy(true); setNotice("Queueing durable task…");
    try {
      const payload = {
        title: title.trim(), goal: goal.trim(), context: projectId ? { project_id: projectId } : {},
        orchestration_enabled: orchestration, memory_enabled: memory, memory_limit: 8,
        auto_route: autoRoute, free_only: freeOnly, routing_strategy: routing, max_steps: steps,
        ...(model.trim() ? { model: model.trim() } : {}),
        ...(!autoRoute && providerId ? { provider_connection_id: providerId } : {}),
        ...(skillId ? { skill_package_id: skillId } : {}),
        ...(limit !== undefined ? { budget_limit_usd: limit } : {}),
      };
      const task = await api.createTask(workspaceId, payload, window.crypto.randomUUID());
      if (!alive.current || operationEpoch !== workspaceEpoch.current || operationWorkspace !== workspaceId) return;
      setTitle(""); setGoal(""); setSelectedId(task.id); setNotice("Task queued. A running EnvFix worker must claim it before execution begins.");
      await refresh(true, false);
    } catch (error) { if (alive.current && operationEpoch === workspaceEpoch.current && operationWorkspace === workspaceId) setNotice(error instanceof Error ? error.message : "Task could not be queued."); }
    finally { if (alive.current && operationEpoch === workspaceEpoch.current && operationWorkspace === workspaceId) setBusy(false); }
  }

  async function runAction(action: "cancel" | "retry" | "approve" | "reject", approvalId?: string) {
    if (!selectedId || busy) return;
    const operationEpoch = workspaceEpoch.current;
    const operationWorkspace = workspaceId;
    const taskId = selectedId;
    setBusy(true);
    try {
      if (action === "cancel") await api.cancelTask(operationWorkspace, taskId);
      else if (action === "retry") await api.retryTask(operationWorkspace, taskId);
      else if (approvalId) await api.decideApproval(operationWorkspace, taskId, approvalId, action);
      if (!alive.current || operationEpoch !== workspaceEpoch.current || operationWorkspace !== workspaceId || selectedIdRef.current !== taskId) return;
      setNotice(action === "approve" || action === "reject" ? "Approval decision recorded. The task has been returned to the queue." : action === "retry" ? "Failed task requeued." : "Cancellation request submitted.");
      await refresh(true, false);
      if (alive.current && operationEpoch === workspaceEpoch.current && operationWorkspace === workspaceId && selectedIdRef.current === taskId) await loadDetail(taskId);
    } catch (error) { if (alive.current && operationEpoch === workspaceEpoch.current && operationWorkspace === workspaceId && selectedIdRef.current === taskId) setNotice(error instanceof Error ? error.message : "Action could not be completed."); }
    finally { if (alive.current && operationEpoch === workspaceEpoch.current && operationWorkspace === workspaceId) setBusy(false); }
  }

  if (!workspaceId) return <div className="agent-empty"><h2>Select a workspace</h2><p>Choose a workspace to inspect its durable agent tasks.</p></div>;

  return <div className="agent-workspace">
    <div className="agent-heading"><div><h2>Durable AI tasks</h2><p>Queue work, follow execution evidence, and make explicit approval decisions.</p></div><button type="button" className="chat-secondary" onClick={() => void refresh(true)} disabled={busy}>Refresh</button></div>
    <p className="agent-notice" role="status" aria-live="polite">{notice}</p>
    <div className="agent-grid">
      <section className="agent-panel">
        <h3>Create a task</h3>
        <p className="chat-muted">Tasks are durable and workspace-scoped. A separate EnvFix worker must be running to execute queued work.</p>
        <form className="agent-form" onSubmit={createTask}>
          <label>Task title<input required minLength={3} maxLength={160} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Prepare a research brief" /></label>
          <label>What should the AI accomplish?<textarea required minLength={10} maxLength={20000} rows={4} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Describe the outcome and important constraints." /></label>
          <label>Project context (optional)<select value={projectId} onChange={(e) => setProjectId(e.target.value)}><option value="">No project context</option>{projects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label>Enabled skill (optional)<select value={skillId} onChange={(e) => setSkillId(e.target.value)}><option value="">No skill — general task</option>{skills.map((item) => <option key={item.id} value={item.id}>{item.name} · v{item.version}</option>)}</select></label>
          <label className="agent-check"><input type="checkbox" checked={autoRoute} onChange={(e) => setAutoRoute(e.target.checked)} disabled={freeOnly} /> Automatically select the provider</label>
          <label>Provider connection<select value={providerId} onChange={(e) => setProviderId(e.target.value)} disabled={autoRoute}><option value="">Choose provider</option>{providers.filter((item) => item.is_enabled).map((item) => <option key={item.id} value={item.id}>{item.label} · {item.provider} · {item.default_model}</option>)}</select></label>
          <label className="agent-check"><input type="checkbox" checked={freeOnly} onChange={(e) => { setFreeOnly(e.target.checked); if (e.target.checked) setAutoRoute(false); }} /> Free-only — OpenRouter, no paid fallback</label>
          <label>Model override (optional)<input maxLength={120} value={model} onChange={(e) => setModel(e.target.value)} placeholder="Leave blank to use connection default" /></label>
          <div className="agent-two-col">
            <label>Routing strategy<select value={routing} onChange={(e) => setRouting(e.target.value as typeof routing)} disabled={!autoRoute}><option value="cost_optimized">Lowest estimated cost</option><option value="balanced">Balanced quality and cost</option><option value="quality_first">Highest measured quality</option></select></label>
            <label>Maximum steps<input type="number" min={1} max={100} value={maxSteps} onChange={(e) => setMaxSteps(e.target.value)} required /></label>
          </div>
          <label>Estimated budget limit (USD, optional)<input type="number" min="0.000001" max="1000" step="0.000001" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="Requires configured token prices" /></label>
          <label className="agent-check"><input type="checkbox" checked={memory} onChange={(e) => setMemory(e.target.checked)} /> Use workspace memory</label>
          <label className="agent-check"><input type="checkbox" checked={orchestration} onChange={(e) => setOrchestration(e.target.checked)} /> Use Planner–Executor–Verifier (one bounded revision)</label>
          <button className="chat-send" disabled={busy}>{busy ? "Working…" : "Queue AI task"}</button>
        </form>
      </section>
      <section className="agent-panel">
        <div className="agent-panel-heading"><h3>Task history</h3><span>{tasks.length} recent</span></div>
        {!tasks.length && <p className="chat-muted">No tasks have been queued yet.</p>}
        <div className="agent-task-list">{tasks.map((task) => <button type="button" key={task.id} className={selectedId === task.id ? "agent-task-card selected" : "agent-task-card"} onClick={() => setSelectedId(task.id)}>
          <span className={statusClass(task.status)}>{task.status.replaceAll("_", " ")}</span><strong>{task.title}</strong><small>{task.id.slice(0, 8)} · Attempt {task.attempt_count}/{task.max_attempts}</small><span className="agent-task-goal">{task.goal}</span><small>Updated {timestamp(task.updated_at)}</small>
        </button>)}</div>
      </section>
    </div>
    <section className="agent-panel agent-detail">
      <div className="agent-panel-heading"><div><h3>Execution details</h3><p className="chat-muted">{detail ? detail.id : "Select a task to inspect its execution."}</p></div>
        <div className="agent-actions">
          {detail && ["queued", "running", "waiting_approval"].includes(detail.status) && <button type="button" className="chat-secondary" onClick={() => void runAction("cancel")} disabled={busy}>Cancel task</button>}
          {detail?.status === "failed" && <button type="button" className="chat-secondary" onClick={() => void runAction("retry")} disabled={busy}>Retry failed task</button>}
        </div>
      </div>
      {!detail && <p className="chat-muted">Task results, approvals, timeline events and completed checkpoints will appear here.</p>}
      {detail && <>
        <div className="agent-metrics"><div><span>Worker</span><strong>{detail.worker_id || "No active worker"}</strong></div><div><span>Last heartbeat</span><strong>{timestamp(detail.heartbeat_at)}</strong></div><div><span>Lease expires</span><strong>{timestamp(detail.lease_expires_at)}</strong></div><div><span>Started</span><strong>{timestamp(detail.started_at)}</strong></div><div><span>Completed</span><strong>{timestamp(detail.completed_at)}</strong></div></div>
        {detail.error_summary && <p className="agent-error">Latest error: {detail.error_summary}</p>}
        <h4>Result</h4><OrchestrationReport value={detail.result?.orchestration} /><pre className="agent-output">{typeof detail.result?.content === "string" ? detail.result.content : detail.result ? safeJson(detail.result) : "No result has been recorded yet."}</pre>
        <h4>Human approval requests ({approvals.length})</h4>
        {approvals.map((approval) => <article className="agent-approval" key={approval.id}><div><strong>{approval.tool_name} · {approval.status}</strong><p>{approval.summary}</p></div><pre className="agent-output">{safeJson(approval.arguments)}</pre><small>Requested {timestamp(approval.created_at)}{approval.decided_at ? " · Decided " + timestamp(approval.decided_at) : ""}</small>
          {approval.status === "pending" && detail.status === "waiting_approval" && <div className="agent-actions"><button type="button" className="chat-secondary" onClick={() => void runAction("approve", approval.id)} disabled={busy}>Approve exact action</button><button type="button" className="chat-secondary" onClick={() => void runAction("reject", approval.id)} disabled={busy}>Reject action</button></div>}
        </article>)}
        {!approvals.length && <p className="chat-muted">No human approval checkpoints.</p>}
        <h4>Execution timeline ({detail.events?.length || 0})</h4>
        <ol className="agent-timeline">{(detail.events || []).map((event) => <li key={event.id}><strong>{event.event_type.replaceAll(".", " · ")}</strong><p>{event.message}</p><small>{timestamp(event.created_at)}</small>{Object.keys(event.payload || {}).length > 0 && <details><summary>Event metadata</summary><pre className="agent-output">{safeJson(event.payload)}</pre></details>}</li>)}</ol>
        <h4>Completed checkpoints ({checkpoints.length})</h4>
        {checkpoints.map((checkpoint) => <details className="agent-checkpoint" key={checkpoint.step_key + checkpoint.created_by_attempt}><summary>{checkpoint.step_index}. {checkpoint.step_key} · attempt {checkpoint.created_by_attempt}</summary><small>Saved {timestamp(checkpoint.created_at)} · SHA-256 {checkpoint.output_digest}</small><pre className="agent-output">{safeJson(checkpoint.output)}</pre></details>)}
        {!checkpoints.length && <p className="chat-muted">No completed checkpoints yet.</p>}
      </>}
    </section>
  </div>;
}
