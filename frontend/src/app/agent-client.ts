import type { AuthClient } from "./auth-client";

export interface AgentTask {
  id: string; title: string; goal: string; status: string; workspace_id: number;
  provider_connection_id: string | null; skill_package_id: string | null; model_override: string | null;
  free_only: boolean; context: Record<string, unknown>; orchestration_enabled: boolean;
  memory_enabled: boolean; memory_limit: number; memory_query: string | null; memory_categories: string[];
  budget_limit_usd: number | null; max_steps: number; max_attempts: number; attempt_count: number;
  worker_id: string | null; lease_expires_at: string | null; heartbeat_at: string | null;
  next_attempt_at: string | null; result: Record<string, unknown> | null; error_summary: string | null;
  created_at: string; updated_at: string; started_at: string | null; completed_at: string | null;
  events?: AgentTaskEvent[];
}
export interface AgentTaskEvent { id: number; event_type: string; message: string; payload: Record<string, unknown>; created_at: string }
export interface AgentCheckpoint { step_key: string; step_index: number; status: string; output: unknown; output_digest: string; created_by_attempt: number; created_at: string; updated_at: string }
export interface AgentApproval { id: string; step_key: string; tool_name: string; arguments: Record<string, unknown>; summary: string; status: string; created_at: string; decided_at: string | null }
export interface AgentProvider { id: string; provider: string; label: string; default_model: string; is_enabled: boolean }
export interface AgentSkill { id: string; name: string; slug: string; version: string; enabled: boolean }
export interface AgentProject { id: string; name: string; description: string }
export interface CreateAgentTask {
  title: string; goal: string; context: Record<string, unknown>; orchestration_enabled: boolean;
  memory_enabled: boolean; memory_limit: number; memory_query?: string; auto_route: boolean;
  free_only: boolean; model?: string; routing_strategy: "cost_optimized" | "balanced" | "quality_first";
  provider_connection_id?: string; skill_package_id?: string; budget_limit_usd?: number; max_steps: number;
}

const base = (workspaceId: string) => "/api/workspaces/" + encodeURIComponent(workspaceId);
const taskPath = (workspaceId: string, taskId: string) => base(workspaceId) + "/tasks/" + encodeURIComponent(taskId);

export class AgentClient {
  constructor(private readonly auth: AuthClient) {}
  listTasks(workspaceId: string): Promise<AgentTask[]> { return this.auth.request(base(workspaceId) + "/tasks?limit=100"); }
  getTask(workspaceId: string, taskId: string): Promise<AgentTask> { return this.auth.request(taskPath(workspaceId, taskId)); }
  createTask(workspaceId: string, payload: CreateAgentTask, idempotencyKey: string): Promise<AgentTask> {
    return this.auth.request(base(workspaceId) + "/tasks", { method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify(payload) });
  }
  cancelTask(workspaceId: string, taskId: string): Promise<AgentTask> {
    return this.auth.request(taskPath(workspaceId, taskId) + "/cancel", { method: "POST" });
  }
  retryTask(workspaceId: string, taskId: string): Promise<{ id: string; status: string; attempt_count: number }> {
    return this.auth.request(taskPath(workspaceId, taskId) + "/retry", { method: "POST" });
  }
  checkpoints(workspaceId: string, taskId: string): Promise<AgentCheckpoint[]> {
    return this.auth.request(taskPath(workspaceId, taskId) + "/checkpoints");
  }
  approvals(workspaceId: string, taskId: string): Promise<AgentApproval[]> {
    return this.auth.request(taskPath(workspaceId, taskId) + "/approvals");
  }
  decideApproval(workspaceId: string, taskId: string, approvalId: string, decision: "approve" | "reject"): Promise<{ id: string; status: string; task_status: string }> {
    return this.auth.request(taskPath(workspaceId, taskId) + "/approvals/" + encodeURIComponent(approvalId) + "/decision", {
      method: "POST", body: JSON.stringify({ decision }),
    });
  }
  providers(workspaceId: string): Promise<AgentProvider[]> { return this.auth.request(base(workspaceId) + "/providers"); }
  skills(workspaceId: string): Promise<AgentSkill[]> { return this.auth.request(base(workspaceId) + "/skills?enabled=true&limit=100"); }
  projects(workspaceId: string): Promise<AgentProject[]> { return this.auth.request(base(workspaceId) + "/projects"); }
}
